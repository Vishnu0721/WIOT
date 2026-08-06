"""Map OS-agent Atlas telemetry documents → API Device / metrics shapes."""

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


def _memory_percent(doc: dict[str, Any]) -> float:
    memory = doc.get("memory_utilization")
    if isinstance(memory, dict):
        return float(memory.get("percent") or 0)
    if isinstance(memory, (int, float)):
        return float(memory)
    return 0.0


def _app_count(doc: dict[str, Any]) -> int:
    apps = doc.get("running_applications")
    if isinstance(apps, dict):
        if "count" in apps:
            return int(apps.get("count") or 0)
        listed = apps.get("apps")
        if isinstance(listed, list):
            return len(listed)
    return 0


def _rdp_count(doc: dict[str, Any]) -> int | None:
    rdp = doc.get("remote_desktop_connections")
    if isinstance(rdp, dict) and "count" in rdp:
        return int(rdp.get("count") or 0)
    return None


def _derive_status(last_seen: datetime) -> DeviceStatus:
    age = (datetime.now(timezone.utc) - last_seen).total_seconds()
    if age <= 120:
        return DeviceStatus.ONLINE
    if age <= 900:
        return DeviceStatus.DEGRADED
    return DeviceStatus.OFFLINE


def device_id_from_name(device_name: str) -> str:
    """Stable id for portal routes — agent uses hostname-style device_name."""
    return device_name.strip()


def map_telemetry_doc_to_device(doc: dict[str, Any]) -> DeviceOut | None:
    device_name = str(doc.get("device_name") or "").strip()
    if not device_name:
        return None

    last_seen = _as_utc(doc.get("timestamp"))
    network = doc.get("network_response_time")
    network_ms = float(network) if isinstance(network, (int, float)) else 0.0

    return DeviceOut(
        id=device_id_from_name(device_name),
        name=device_name,
        hostname=device_name,
        platform=DevicePlatform.WINDOWS,
        status=_derive_status(last_seen),
        lastSeenAt=last_seen,
        vitals=DeviceVitals(
            cpuPercent=float(doc.get("cpu_utilization") or 0),
            memoryPercent=_memory_percent(doc),
            threadCount=int(doc.get("running_threads") or 0),
            networkLatencyMs=network_ms,
            runningAppCount=_app_count(doc),
            rdpSessionCount=_rdp_count(doc),
        ),
        tags=["agent", "atlas"],
    )


def map_doc_to_metric_samples(doc: dict[str, Any], device_id: str) -> list[MetricSampleOut]:
    recorded_at = _as_utc(doc.get("timestamp"))
    samples: list[MetricSampleOut] = []

    if doc.get("cpu_utilization") is not None:
        samples.append(
            MetricSampleOut(
                deviceId=device_id,
                kind=MetricKind.CPU,
                value=float(doc["cpu_utilization"]),
                unit="%",
                recordedAt=recorded_at,
            )
        )

    mem = _memory_percent(doc)
    if doc.get("memory_utilization") is not None:
        samples.append(
            MetricSampleOut(
                deviceId=device_id,
                kind=MetricKind.MEMORY,
                value=mem,
                unit="%",
                recordedAt=recorded_at,
            )
        )

    if doc.get("running_threads") is not None:
        samples.append(
            MetricSampleOut(
                deviceId=device_id,
                kind=MetricKind.THREADS,
                value=float(doc["running_threads"]),
                unit="count",
                recordedAt=recorded_at,
            )
        )

    network = doc.get("network_response_time")
    if isinstance(network, (int, float)):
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


def map_doc_to_running_apps(doc: dict[str, Any]) -> list[RunningAppOut]:
    apps_block = doc.get("running_applications")
    if not isinstance(apps_block, dict):
        return []
    names = apps_block.get("apps")
    if not isinstance(names, list):
        return []
    result: list[RunningAppOut] = []
    for index, name in enumerate(names[:150]):
        label = str(name).strip()
        if not label:
            continue
        result.append(
            RunningAppOut(
                name=label,
                pid=index + 1,
                cpuPercent=0.0,
                memoryMb=0.0,
            )
        )
    return result
