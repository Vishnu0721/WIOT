"""Fleet assistant — data-backed intents (LLM-swappable later)."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod

from app.config import Settings, get_settings
from app.repositories.interfaces import UnitOfWork
from app.schemas import (
    AlertOut,
    AssistantChatOut,
    AssistantDeviceRef,
    DeviceOut,
    DeviceStatus,
)
from app.services.alert_service import AlertService
from app.services.device_service import DeviceService

_HELP = (
    "I answer from live fleet data (no generative model yet). Try:\n"
    "- Which devices are offline?\n"
    "- Which devices are unhealthy / high CPU?\n"
    "- List devices\n"
    "- Show open alerts\n"
    "- Status of <device name or hostname>"
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _device_ref(device: DeviceOut) -> AssistantDeviceRef:
    return AssistantDeviceRef(
        id=device.id,
        name=device.name,
        path=f"/devices/{device.id}",
    )


def _format_device_line(device: DeviceOut) -> str:
    cpu = device.vitals.cpu_percent
    mem = device.vitals.memory_percent
    return (
        f"- **{device.name}** (`{device.hostname}`) — {device.status.value}, "
        f"CPU {cpu:.0f}%, memory {mem:.0f}%"
    )


def _match_device(devices: list[DeviceOut], query: str) -> DeviceOut | None:
    q = _normalize(query)
    if not q:
        return None
    for device in devices:
        hay = (
            _normalize(device.id),
            _normalize(device.name),
            _normalize(device.hostname),
        )
        if q in hay or any(q in part for part in hay):
            return device
    # Token overlap on name/hostname
    tokens = [t for t in re.split(r"[^a-z0-9]+", q) if len(t) >= 2]
    if not tokens:
        return None
    best: DeviceOut | None = None
    best_score = 0
    for device in devices:
        blob = f"{device.id} {device.name} {device.hostname}".lower()
        score = sum(1 for t in tokens if t in blob)
        if score > best_score:
            best_score = score
            best = device
    return best if best_score > 0 else None


def _extract_status_query(message: str) -> str | None:
    patterns = (
        r"\bstatus of\s+(.+)$",
        r"\bhow is\s+(.+)$",
        r"\bhow'?s\s+(.+)$",
        r"\btell me about\s+(.+)$",
        r"\babout\s+(?:device\s+)?(.+)$",
        r"\bdevice\s+(.+)$",
        r"\bcheck\s+(.+)$",
    )
    text = message.strip()
    lowered = text.lower()
    for pattern in patterns:
        match = re.search(pattern, lowered, flags=re.IGNORECASE)
        if match:
            return match.group(1).strip(" ?.!,")
    return None


class IAssistantService(ABC):
    """Data-backed fleet Q&A. Generative LLM is out of scope; keep this interface if one is added later."""

    @abstractmethod
    def chat(self, message: str) -> AssistantChatOut:
        raise NotImplementedError


class DataBackedAssistantService(IAssistantService):
    def __init__(
        self,
        uow: UnitOfWork,
        settings: Settings | None = None,
    ) -> None:
        self._devices = DeviceService(uow)
        self._alerts = AlertService(uow)
        self._settings = settings or get_settings()

    def chat(self, message: str) -> AssistantChatOut:
        text = message.strip()
        if not text:
            return AssistantChatOut(reply=_HELP, intent="help", devices=[])

        normalized = _normalize(text)
        if self._is_help(normalized):
            return AssistantChatOut(reply=_HELP, intent="help", devices=[])

        status_q = _extract_status_query(text)
        devices = self._devices.list_devices().data

        if status_q is not None:
            return self._answer_status(devices, status_q)

        if self._is_offline(normalized):
            return self._answer_offline(devices)

        if self._is_alerts(normalized):
            alerts = self._alerts.list_alerts().data
            return self._answer_alerts(alerts, devices)

        if self._is_unhealthy(normalized):
            return self._answer_unhealthy(devices)

        if self._is_list_devices(normalized):
            return self._answer_list(devices)

        return AssistantChatOut(
            reply=(
                "I am not sure what you mean yet.\n\n" + _HELP
            ),
            intent="unknown",
            devices=[],
        )

    @staticmethod
    def _is_help(normalized: str) -> bool:
        return any(
            key in normalized
            for key in (
                "help",
                "what can you",
                "what do you",
                "how do i",
                "commands",
            )
        )

    @staticmethod
    def _is_offline(normalized: str) -> bool:
        return any(
            key in normalized
            for key in ("offline", "not online", "disconnected", "unreachable")
        )

    @staticmethod
    def _is_alerts(normalized: str) -> bool:
        return "alert" in normalized

    @staticmethod
    def _is_unhealthy(normalized: str) -> bool:
        return any(
            key in normalized
            for key in (
                "unhealthy",
                "high cpu",
                "high memory",
                "degraded",
                "critical",
                "problem",
                "issues",
                "sick",
            )
        ) or (
            "cpu" in normalized
            and any(w in normalized for w in ("high", "hot", "above", "over", "spike"))
        )

    @staticmethod
    def _is_list_devices(normalized: str) -> bool:
        return any(
            key in normalized
            for key in (
                "list device",
                "list devices",
                "show device",
                "show devices",
                "all device",
                "all devices",
                "fleet",
                "inventory",
                "how many device",
            )
        ) or normalized in {"devices", "device list"}

    def _answer_list(self, devices: list[DeviceOut]) -> AssistantChatOut:
        if not devices:
            return AssistantChatOut(
                reply="No devices found in the fleet yet.",
                intent="list_devices",
                devices=[],
            )
        lines = [f"Found **{len(devices)}** device(s):", ""]
        lines.extend(_format_device_line(d) for d in devices)
        return AssistantChatOut(
            reply="\n".join(lines),
            intent="list_devices",
            devices=[_device_ref(d) for d in devices],
        )

    def _answer_offline(self, devices: list[DeviceOut]) -> AssistantChatOut:
        offline = [d for d in devices if d.status == DeviceStatus.OFFLINE]
        if not offline:
            return AssistantChatOut(
                reply="All devices currently report online (or degraded) — none are offline.",
                intent="offline_devices",
                devices=[],
            )
        lines = [f"**{len(offline)}** offline device(s):", ""]
        lines.extend(_format_device_line(d) for d in offline)
        return AssistantChatOut(
            reply="\n".join(lines),
            intent="offline_devices",
            devices=[_device_ref(d) for d in offline],
        )

    def _answer_unhealthy(self, devices: list[DeviceOut]) -> AssistantChatOut:
        cpu_limit = self._settings.alert_cpu_percent
        mem_limit = self._settings.alert_memory_percent
        unhealthy: list[DeviceOut] = []
        for device in devices:
            if device.status in (DeviceStatus.OFFLINE, DeviceStatus.DEGRADED):
                unhealthy.append(device)
                continue
            if device.vitals.cpu_percent >= cpu_limit:
                unhealthy.append(device)
                continue
            if device.vitals.memory_percent >= mem_limit:
                unhealthy.append(device)
        if not unhealthy:
            return AssistantChatOut(
                reply=(
                    f"No unhealthy devices right now "
                    f"(thresholds: CPU >= {cpu_limit:g}%, memory >= {mem_limit:g}%, "
                    "or status offline/degraded)."
                ),
                intent="unhealthy_devices",
                devices=[],
            )
        lines = [
            f"**{len(unhealthy)}** unhealthy device(s) "
            f"(offline/degraded or CPU >= {cpu_limit:g}% / memory >= {mem_limit:g}%):",
            "",
        ]
        lines.extend(_format_device_line(d) for d in unhealthy)
        return AssistantChatOut(
            reply="\n".join(lines),
            intent="unhealthy_devices",
            devices=[_device_ref(d) for d in unhealthy],
        )

    def _answer_alerts(
        self,
        alerts: list[AlertOut],
        devices: list[DeviceOut],
    ) -> AssistantChatOut:
        open_alerts = [a for a in alerts if not a.acknowledged]
        by_id = {d.id: d for d in devices}
        if not open_alerts:
            return AssistantChatOut(
                reply="There are no open alerts.",
                intent="open_alerts",
                devices=[],
            )
        lines = [f"**{len(open_alerts)}** open alert(s):", ""]
        refs: list[AssistantDeviceRef] = []
        seen: set[str] = set()
        for alert in sorted(open_alerts, key=lambda a: a.created_at, reverse=True)[:20]:
            lines.append(
                f"- [{alert.severity.value}] **{alert.title}** — {alert.device_name}: "
                f"{alert.message}"
            )
            device = by_id.get(alert.device_id)
            if device is not None and device.id not in seen:
                refs.append(_device_ref(device))
                seen.add(device.id)
            elif alert.device_id not in seen:
                refs.append(
                    AssistantDeviceRef(
                        id=alert.device_id,
                        name=alert.device_name,
                        path=f"/devices/{alert.device_id}",
                    )
                )
                seen.add(alert.device_id)
        return AssistantChatOut(
            reply="\n".join(lines),
            intent="open_alerts",
            devices=refs,
        )

    def _answer_status(
        self,
        devices: list[DeviceOut],
        query: str,
    ) -> AssistantChatOut:
        device = _match_device(devices, query)
        if device is None:
            return AssistantChatOut(
                reply=f'I could not find a device matching "{query}".',
                intent="device_status",
                devices=[],
            )
        reply = (
            f"**{device.name}**\n"
            f"- Hostname: `{device.hostname}`\n"
            f"- Platform: {device.platform.value}\n"
            f"- Status: {device.status.value}\n"
            f"- CPU: {device.vitals.cpu_percent:.1f}%\n"
            f"- Memory: {device.vitals.memory_percent:.1f}%\n"
            f"- Threads: {device.vitals.thread_count}\n"
            f"- Network latency: {device.vitals.network_latency_ms:.0f} ms\n"
            f"- Running apps: {device.vitals.running_app_count}"
        )
        return AssistantChatOut(
            reply=reply,
            intent="device_status",
            devices=[_device_ref(device)],
        )
