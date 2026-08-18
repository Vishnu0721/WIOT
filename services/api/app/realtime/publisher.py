from __future__ import annotations

import logging
import threading
import time
from typing import Any

import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

ALLOWED_EVENTS = frozenset(
    {
        "device.updated",
        "telemetry.batch",
        "alert.acknowledged",
        "alert.created",
        "command.updated",
    }
)

# After a timeout/unreachable realtime service, skip notifies so command
# delivery and fleet reads are not blocked 1.5s per event.
_CIRCUIT_SECONDS = 20.0


class RealtimePublisher:
    """
    Outbound adapter: FastAPI → realtime /internal/notify.
    Failures are logged, never raised to callers (API reliability first).
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._client: httpx.Client | None = None
        self._lock = threading.Lock()
        self._down_until = 0.0
        self._logged_down = False

    @property
    def enabled(self) -> bool:
        return bool(self._settings.realtime_enabled and self._settings.realtime_url)

    def _get_client(self) -> httpx.Client:
        if self._client is None or self._client.is_closed:
            self._client = httpx.Client(
                timeout=self._settings.realtime_timeout_seconds,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._client

    def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            self._client.close()

    def publish(
        self,
        *,
        event: str,
        payload: dict[str, Any] | None = None,
        device_id: str | None = None,
    ) -> None:
        self.publish_many(
            [
                {
                    "event": event,
                    "payload": payload or {},
                    "deviceId": device_id,
                }
            ]
        )

    def publish_many(self, events: list[dict[str, Any]]) -> None:
        if not self.enabled or not events:
            return

        now = time.monotonic()
        with self._lock:
            if now < self._down_until:
                return

        normalized: list[dict[str, Any]] = []
        for item in events:
            event_name = str(item.get("event", ""))
            if event_name not in ALLOWED_EVENTS:
                logger.warning("Skipping unknown realtime event: %s", event_name)
                continue
            normalized.append(
                {
                    "event": event_name,
                    "payload": item.get("payload") or {},
                    "deviceId": item.get("deviceId"),
                }
            )

        if not normalized:
            return

        # Single HTTP round-trip when multiple events share one write.
        body: dict[str, Any]
        if len(normalized) == 1:
            body = normalized[0]
        else:
            body = {"events": normalized}

        headers = {"X-Realtime-Key": self._settings.realtime_notify_key}
        url = self._settings.realtime_url.rstrip("/") + "/internal/notify"

        try:
            response = self._get_client().post(url, json=body, headers=headers)
            if response.status_code >= 400:
                self._open_circuit(
                    f"HTTP {response.status_code}: {response.text[:200]}"
                )
                return
            with self._lock:
                self._down_until = 0.0
                self._logged_down = False
        except Exception as exc:  # noqa: BLE001 — never break API writes
            self._open_circuit(str(exc))

    def _open_circuit(self, reason: str) -> None:
        with self._lock:
            self._down_until = time.monotonic() + _CIRCUIT_SECONDS
            first = not self._logged_down
            self._logged_down = True
        if first:
            logger.warning(
                "Realtime notify failed (%s). Pausing notifies for %.0fs so "
                "API requests are not blocked.",
                reason,
                _CIRCUIT_SECONDS,
            )


_publisher: RealtimePublisher | None = None


def get_realtime_publisher() -> RealtimePublisher:
    global _publisher
    if _publisher is None:
        _publisher = RealtimePublisher()
    return _publisher


def shutdown_realtime_publisher() -> None:
    global _publisher
    if _publisher is not None:
        _publisher.close()
        _publisher = None
