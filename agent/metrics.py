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
    def _count() -> int:
        total = 0
        for proc in psutil.process_iter():
            try:
                total += proc.num_threads()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                # Process died or is protected mid-scan; skipping is correct.
                continue
        return total

    return {"total_threads": await asyncio.to_thread(_count)}


async def get_running_applications() -> dict:
    def _list() -> list[str]:
        names = set()
        for proc in psutil.process_iter(["name"]):
            try:
                name = proc.info["name"]
                if name:
                    names.add(name)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return sorted(names)

    apps = await asyncio.to_thread(_list)
    return {"running_applications_count": len(apps), "running_applications": apps}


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


async def get_remote_desktop_connections() -> dict:
    if platform.system() != "Windows":
        return {"rdp_sessions": "Unavailable on this platform"}

    def _query():
        try:
            output = subprocess.check_output(
                ["query", "user"], stderr=subprocess.STDOUT, text=True, timeout=5
            )
            return [line.strip() for line in output.splitlines()[1:] if line.strip()]
        except subprocess.CalledProcessError:
            # Non-zero exit from `query user` means "no sessions", not a failure.
            return []
        except FileNotFoundError:
            logger.log("WARNING", "RDP sessions unavailable", "'query' command not found")
            return "Unavailable"
        except subprocess.TimeoutExpired:
            logger.log("WARNING", "RDP sessions unavailable", "'query user' timed out")
            return "Unavailable"

    return {"rdp_sessions": await asyncio.to_thread(_query)}


_ALL_METRIC_FUNCS = {
    "cpu_utilization": get_cpu_utilization,
    "memory_utilization": get_memory_utilization,
    "running_threads": get_running_threads,
    "running_applications": get_running_applications,
    "network_response_time": get_network_response_time,
    "remote_desktop_connections": get_remote_desktop_connections,
}

# Payload fields each metric contributes — used to prove a disabled metric
# leaves nothing behind in the telemetry document.
_ALL_PAYLOAD_FIELDS = {
    "cpu_utilization": ("cpu_percent",),
    "memory_utilization": ("memory",),
    "running_threads": ("total_threads",),
    "running_applications": ("running_applications_count", "running_applications"),
    "network_response_time": ("network_latency_ms",),
    "remote_desktop_connections": ("rdp_sessions",),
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
