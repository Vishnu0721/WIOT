"""Map OS-agent Atlas telemetry documents → API Device / metrics shapes.

Supports two on-disk shapes (P2 contract):
1) Portal-style: device_name, cpu_utilization, memory_utilization, …
2) OS-agent backend style: device_id, cpu_percent, memory{percent}, …
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.schemas import (
    DeviceOut,
    DevicePlatform,
    DeviceStatus,
    DeviceVitals,
    MetricKind,
    MetricSampleOut,
    RunningAppOut,
)


def _as_utc(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, str):
        cleaned = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(cleaned)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def resolve_device_key(doc: dict[str, Any]) -> str:
    """Canonical inventory key — prefer device_name, then device_id, hostname.

    Contract (D): agents should always set a stable human `device_name` (hostname).
    When present, that becomes the inventory key so UUID-only rows stop proliferating.
    """
    for key in ("device_name", "device_id", "deviceId", "hostname"):
        raw = doc.get(key)
        if raw is None:
            continue
        text = str(raw).strip()
        if text and text.lower() not in {"none", "null"}:
            return text
    return ""


def _is_technical_id(value: str) -> bool:
    text = value.strip()
    if not text:
        return True
    upper = text.upper()
    if upper.startswith("WIOT-"):
        return True
    return len(text) == 36 and text.count("-") == 4


def resolve_human_label(doc: dict[str, Any], fallback: str) -> str:
    """Human display label — never prefer raw WIOT-/UUID when a hostname exists."""
    for key in ("device_name", "hostname"):
        raw = doc.get(key)
        if raw is None:
            continue
        text = str(raw).strip()
        if text and not _is_technical_id(text):
            return text
    if fallback and not _is_technical_id(fallback):
        return fallback
    return fallback


def _first_number(*values: Any) -> float | None:
    for value in values:
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, dict) and "percent" in value:
            try:
                return float(value.get("percent") or 0)
            except (TypeError, ValueError):
                return None
    return None


def _memory_percent(doc: dict[str, Any]) -> float:
    value = _first_number(doc.get("memory_utilization"), doc.get("memory"))
    return float(value or 0)


def _cpu_percent(doc: dict[str, Any]) -> float:
    value = _first_number(doc.get("cpu_utilization"), doc.get("cpu_percent"))
    return float(value or 0)


def _thread_count(doc: dict[str, Any]) -> int:
    value = _first_number(doc.get("running_threads"), doc.get("total_threads"))
    return int(value or 0)


def _network_ms(doc: dict[str, Any]) -> float:
    value = _first_number(
        doc.get("network_response_time"),
        doc.get("network_latency_ms"),
    )
    return float(value or 0)


def _app_count(doc: dict[str, Any]) -> int:
    if doc.get("running_applications_count") is not None:
        try:
            return int(doc.get("running_applications_count") or 0)
        except (TypeError, ValueError):
            pass

    apps = doc.get("running_applications")
    if isinstance(apps, dict):
        if "count" in apps:
            return int(apps.get("count") or 0)
        listed = apps.get("apps")
        if isinstance(listed, list):
            return len(listed)
    if isinstance(apps, list):
        return len(apps)
    return 0


def _rdp_count(doc: dict[str, Any]) -> int | None:
    rdp = doc.get("remote_desktop_connections")
    if isinstance(rdp, dict) and "count" in rdp:
        return int(rdp.get("count") or 0)

    sessions = doc.get("rdp_sessions")
    if isinstance(sessions, (int, float)):
        return int(sessions)
    if isinstance(sessions, dict) and "count" in sessions:
        return int(sessions.get("count") or 0)
    # OS-agent may send "Unavailable"
    return None


def as_utc(value: Any) -> datetime:
    return _as_utc(value)


def _derive_status(last_seen: datetime) -> DeviceStatus:
    age = (datetime.now(timezone.utc) - last_seen).total_seconds()
    if age <= 120:
        return DeviceStatus.ONLINE
    if age <= 900:
        return DeviceStatus.DEGRADED
    return DeviceStatus.OFFLINE


def derive_status(last_seen: datetime) -> DeviceStatus:
    return _derive_status(last_seen)


def device_id_from_name(device_name: str) -> str:
    """Stable id for portal routes — agent uses hostname-style device_name."""
    return device_name.strip()


def _optional_capabilities(doc: dict[str, Any]) -> dict[str, bool] | None:
    """Passthrough only — missing key means legacy (None). Empty dict is preserved."""
    raw = doc.get("capabilities")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        return None
    out: dict[str, bool] = {}
    for key, value in raw.items():
        if isinstance(key, str) and isinstance(value, bool):
            out[key] = value
    return out


def map_telemetry_doc_to_device(doc: dict[str, Any]) -> DeviceOut | None:
    device_key = resolve_device_key(doc)
    if not device_key:
        return None

    last_seen = _as_utc(doc.get("timestamp"))
    label = resolve_human_label(doc, device_key)

    return DeviceOut(
        id=device_id_from_name(device_key),
        name=label,
        hostname=label,
        platform=DevicePlatform.WINDOWS,
        status=_derive_status(last_seen),
        lastSeenAt=last_seen,
        vitals=DeviceVitals(
            cpuPercent=_cpu_percent(doc),
            memoryPercent=_memory_percent(doc),
            threadCount=_thread_count(doc),
            networkLatencyMs=_network_ms(doc),
            runningAppCount=_app_count(doc),
            rdpSessionCount=_rdp_count(doc),
        ),
        tags=["agent", "atlas"],
        capabilities=_optional_capabilities(doc),
    )


def map_doc_to_metric_samples(doc: dict[str, Any], device_id: str) -> list[MetricSampleOut]:
    recorded_at = _as_utc(doc.get("timestamp"))
    samples: list[MetricSampleOut] = []

    cpu = _first_number(doc.get("cpu_utilization"), doc.get("cpu_percent"))
    if cpu is not None:
        samples.append(
            MetricSampleOut(
                deviceId=device_id,
                kind=MetricKind.CPU,
                value=float(cpu),
                unit="%",
                recordedAt=recorded_at,
            )
        )

    if doc.get("memory_utilization") is not None or doc.get("memory") is not None:
        samples.append(
            MetricSampleOut(
                deviceId=device_id,
                kind=MetricKind.MEMORY,
                value=_memory_percent(doc),
                unit="%",
                recordedAt=recorded_at,
            )
        )

    threads = _first_number(doc.get("running_threads"), doc.get("total_threads"))
    if threads is not None:
        samples.append(
            MetricSampleOut(
                deviceId=device_id,
                kind=MetricKind.THREADS,
                value=float(threads),
                unit="count",
                recordedAt=recorded_at,
            )
        )

    network = _first_number(
        doc.get("network_response_time"),
        doc.get("network_latency_ms"),
    )
    if network is not None:
        samples.append(
            MetricSampleOut(
                deviceId=device_id,
                kind=MetricKind.NETWORK_LATENCY,
                value=float(network),
                unit="ms",
                recordedAt=recorded_at,
            )
        )

    return samples


def _positive_pid(raw: Any) -> int | None:
    """Real OS pid only — never invent placeholders (process commands target pid)."""
    if raw is None or raw == "":
        return None
    try:
        pid = int(raw)
    except (TypeError, ValueError):
        return None
    return pid if pid >= 1 else None


def _finite_float(raw: Any, default: float = 0.0) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if value != value:  # NaN
        return default
    return value


def map_doc_to_running_apps(doc: dict[str, Any]) -> list[RunningAppOut]:
    """Map agent `running_applications` → portal rows.

    Supports both shapes written to Atlas:
    - list of process objects (pid + cpu/memory) — preferred
    - `{ count, apps: ["name.exe", ...] }` name-only strings (legacy)

    No hard cap — whatever the agent stored is what the portal returns.
    Name-only rows use pid=0 (display only; process commands stay disabled).
    """
    apps_block = doc.get("running_applications")
    entries: list[Any] = []
    if isinstance(apps_block, dict):
        raw = apps_block.get("apps")
        if isinstance(raw, list):
            entries = raw
    elif isinstance(apps_block, list):
        entries = apps_block

    result: list[RunningAppOut] = []
    for entry in entries:
        if isinstance(entry, dict):
            label = str(entry.get("name") or entry.get("process") or "").strip()
            pid = _positive_pid(entry.get("pid"))
            if not label or pid is None:
                continue
            cpu = _finite_float(
                entry.get("cpuPercent")
                if entry.get("cpuPercent") is not None
                else entry.get("cpu_percent")
            )
            # Agent telemetry uses memory_rss_mb; older/portal shapes use memory_mb.
            mem_raw = (
                entry.get("memoryMb")
                if entry.get("memoryMb") is not None
                else entry.get("memory_mb")
                if entry.get("memory_mb") is not None
                else entry.get("memory_rss_mb")
                if entry.get("memory_rss_mb") is not None
                else entry.get("memoryRssMb")
            )
            mem = _finite_float(mem_raw)
            result.append(
                RunningAppOut(
                    name=label,
                    pid=pid,
                    cpuPercent=round(cpu, 2),
                    memoryMb=round(mem, 1),
                )
            )
            continue

        # Legacy name-only strings — show them; never invent a real OS pid.
        label = str(entry).strip()
        if not label:
            continue
        result.append(
            RunningAppOut(
                name=label,
                pid=0,
                cpuPercent=0.0,
                memoryMb=0.0,
            )
        )

    result.sort(key=lambda app: (app.name.casefold(), app.pid))
    return result


def doc_includes_apps_snapshot(doc: dict[str, Any]) -> bool:
    """True when the agent included a process list (even if empty)."""
    if doc.get("running_applications_count") is not None:
        return True
    return doc.get("running_applications") is not None
