"""Individual telemetry metric collectors. Each function is independent and
safe to call on its own; collect_metrics() runs only the enabled ones.
"""

import asyncio
import platform
import subprocess

import psutil
from ping3 import ping

import config


async def get_cpu_utilization() -> float:
    return await asyncio.to_thread(psutil.cpu_percent, 1)


async def get_memory_utilization() -> dict:
    mem = await asyncio.to_thread(psutil.virtual_memory)
    return {"percent": mem.percent, "used": mem.used, "total": mem.total}


async def get_running_threads() -> int:
    def _count() -> int:
        total = 0
        for proc in psutil.process_iter():
            try:
                total += proc.num_threads()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return total

    return await asyncio.to_thread(_count)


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
    return {"count": len(apps), "apps": apps}


async def get_network_response_time() -> float | None:
    target = config.PING_TARGET_HOST
    try:
        latency = await asyncio.to_thread(ping, target, timeout=2)
    except Exception:
        return None
    if not latency:
        return None
    return round(latency * 1000, 2)


async def get_remote_desktop_connections() -> dict:
    if platform.system() != "Windows":
        return {"count": 0, "sessions": "Unavailable on this platform"}

    def _query() -> dict:
        try:
            output = subprocess.check_output(
                ["query", "user"], stderr=subprocess.STDOUT, text=True, timeout=5
            )
            lines = [line.strip() for line in output.splitlines()[1:] if line.strip()]
            return {"count": len(lines), "sessions": lines}
        except subprocess.CalledProcessError:
            # Non-zero exit typically means "no sessions" rather than a real failure.
            return {"count": 0, "sessions": []}
        except Exception:
            return {"count": 0, "sessions": "Unavailable"}

    return await asyncio.to_thread(_query)


METRIC_FUNCS = {
    "cpu_utilization": get_cpu_utilization,
    "memory_utilization": get_memory_utilization,
    "running_threads": get_running_threads,
    "running_applications": get_running_applications,
    "network_response_time": get_network_response_time,
    "remote_desktop_connections": get_remote_desktop_connections,
}


async def collect_metrics(enabled: dict) -> dict:
    """Collect only the metrics whose key is truthy in `enabled`."""
    active = [key for key, on in enabled.items() if on and key in METRIC_FUNCS]
    if not active:
        return {}
    results = await asyncio.gather(*(METRIC_FUNCS[key]() for key in active))
    return dict(zip(active, results))
