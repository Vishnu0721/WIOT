"""Individual telemetry metric collectors.

Each collector is independent, non-blocking (blocking psutil/subprocess work
is pushed to a worker thread), and returns the telemetry payload fields it
owns. collect_metrics() runs only the enabled ones and merges their output,
so a disabled metric is never collected and never reaches the payload.
"""

import asyncio
import platform
import subprocess

import psutil
from ping3 import ping

import config
import metric_catalog
import process_monitor
from logger import get_logger

logger = get_logger()


async def get_cpu_utilization() -> dict:
    return {"cpu_percent": await asyncio.to_thread(psutil.cpu_percent, 1)}


async def get_memory_utilization() -> dict:
    mem = await asyncio.to_thread(psutil.virtual_memory)
    return {
        "memory": {
            "total": mem.total,
            "used": mem.used,
            "available": mem.available,
            "percent": mem.percent,
        }
    }


async def get_running_threads() -> dict:
    # Shares the cached process scan with the other process-derived metrics.
    snapshot = await asyncio.to_thread(process_monitor.get_snapshot)
    return {"total_threads": snapshot.total_threads}


async def get_running_applications() -> dict:
    """Every running application with its own metrics, plus the counts.

    `running_applications` carries one object per application — name, pid,
    CPU, memory and thread count — rather than a bare name, so the central
    database can answer "what was this machine actually running, and what was
    it costing?" and not merely "what was open".

    `running_applications_count` counts user-level applications;
    `process_count` is every process on the machine including OS
    infrastructure, so the two are never conflated.
    """
    snapshot = await asyncio.to_thread(process_monitor.get_snapshot)
    limit = config.get_applications_limit()
    applications = await asyncio.to_thread(process_monitor.get_applications, snapshot, limit)

    if snapshot.application_count > limit:
        logger.log_throttled(
            "INFO",
            "Application list truncated",
            f"Reporting the {limit} busiest of {snapshot.application_count} applications "
            "(raise applications_limit in config.json to send more)",
            interval=300.0,
        )

    return {
        "running_applications_count": snapshot.application_count,
        "running_applications": applications,
        "process_count": snapshot.process_count,
    }


async def get_top_processes() -> dict:
    """Highest-CPU processes, capped so telemetry documents stay small."""
    snapshot = await asyncio.to_thread(process_monitor.get_snapshot)
    limit = config.get_top_processes_limit()
    top = await asyncio.to_thread(process_monitor.get_top_processes, snapshot, limit)
    if snapshot.errors:
        logger.log_throttled(
            "WARNING",
            "Process collection errors",
            f"{snapshot.errors} process(es) could not be inspected",
        )
    return {"top_processes": top}


async def get_network_response_time() -> dict:
    target = config.PING_TARGET_HOST
    try:
        latency = await asyncio.to_thread(ping, target, timeout=2)
    except OSError as e:
        # Raw sockets need privileges on some systems; report rather than hide.
        logger.log("WARNING", "Network latency unavailable", f"{target}: {e}")
        return {"network_latency_ms": None}

    if not latency:
        return {"network_latency_ms": None}
    return {"network_latency_ms": round(latency * 1000, 2)}


def _sessions_from_psutil() -> list[str] | str:
    """Logged-in sessions via psutil — no external command required.

    Used as the fallback when `query.exe` is missing (it is absent on Windows
    Home and on trimmed images), so a missing optional tool degrades to a
    working answer instead of "Unavailable" forever.
    """
    try:
        users = psutil.users()
    except (OSError, RuntimeError):
        return "Unavailable"

    sessions = []
    for user in users:
        host = (user.host or "").strip()
        # A non-empty, non-local host means the session arrived over the
        # network — that is what "remote desktop connection" means here.
        remote = bool(host) and host not in ("localhost", "127.0.0.1", ":0")
        label = f"{user.name}@{host}" if remote else f"{user.name} (local)"
        sessions.append(label)
    return sessions


async def get_remote_desktop_connections() -> dict:
    """Windows session detection with a psutil fallback.

    Never raises: session information is optional telemetry, and losing it
    must not fail the whole collection cycle.
    """
    if platform.system() != "Windows":
        # Kept working for completeness; the metric catalogue does not offer
        # this metric off Windows, so it is normally never called here.
        return {"rdp_sessions": await asyncio.to_thread(_sessions_from_psutil)}

    def _query():
        try:
            output = subprocess.check_output(
                ["query", "user"], stderr=subprocess.STDOUT, text=True, timeout=5,
                # query.exe is a console program. Without this, a packaged
                # (--windowed) agent flashes a console window on screen every
                # single collection cycle — once a minute, forever.
                creationflags=config.SUBPROCESS_NO_WINDOW,
            )
            return [line.strip() for line in output.splitlines()[1:] if line.strip()]
        except subprocess.CalledProcessError:
            # Non-zero exit from `query user` means "no sessions", not a failure.
            return []
        except (FileNotFoundError, OSError):
            # query.exe not present on this SKU — fall back rather than warn
            # on every single collection cycle.
            return _sessions_from_psutil()
        except subprocess.TimeoutExpired:
            logger.log_throttled("WARNING", "RDP sessions unavailable", "'query user' timed out")
            return "Unavailable"

    return {"rdp_sessions": await asyncio.to_thread(_query)}


_ALL_METRIC_FUNCS = {
    "cpu_utilization": get_cpu_utilization,
    "memory_utilization": get_memory_utilization,
    "running_threads": get_running_threads,
    "running_applications": get_running_applications,
    "network_response_time": get_network_response_time,
    "remote_desktop_connections": get_remote_desktop_connections,
    "top_processes": get_top_processes,
}

# Payload fields each metric contributes — used to prove a disabled metric
# leaves nothing behind in the telemetry document.
_ALL_PAYLOAD_FIELDS = {
    "cpu_utilization": ("cpu_percent",),
    "memory_utilization": ("memory",),
    "running_threads": ("total_threads",),
    "running_applications": ("running_applications_count", "running_applications", "process_count"),
    "network_response_time": ("network_latency_ms",),
    "remote_desktop_connections": ("rdp_sessions",),
    "top_processes": ("top_processes",),
}

# Platform-filtered: a metric unsupported here is not collectable at all, so
# it cannot be enabled by a stale config.json copied from another OS.
METRIC_FUNCS = {k: v for k, v in _ALL_METRIC_FUNCS.items() if metric_catalog.is_supported(k)}
METRIC_PAYLOAD_FIELDS = {
    k: v for k, v in _ALL_PAYLOAD_FIELDS.items() if metric_catalog.is_supported(k)
}


async def collect_metrics(enabled: dict) -> dict:
    """Collect only the metrics whose key is truthy in `enabled`.

    A collector that raises is logged and skipped, so one failing metric
    cannot stop the rest of the telemetry from being sent.
    """
    active = [key for key, on in enabled.items() if on and key in METRIC_FUNCS]
    if not active:
        return {}

    results = await asyncio.gather(
        *(METRIC_FUNCS[key]() for key in active), return_exceptions=True
    )

    payload = {}
    for key, result in zip(active, results):
        if isinstance(result, BaseException):
            logger.log("ERROR", "Metric collection failed", f"{key}: {result}")
            continue
        payload.update(result)
    return payload
