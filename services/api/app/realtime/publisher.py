from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class RealtimePublisher:
    """
    Outbound adapter: FastAPI → realtime /internal/notify.
    Failures are logged, never raised to callers (API reliability first).
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def enabled(self) -> bool:
        return bool(self._settings.realtime_enabled and self._settings.realtime_url)

    def publish(
        self,
        *,
        event: str,
        payload: dict[str, Any] | None = None,
        device_id: str | None = None,
    ) -> None:
        if not self.enabled:
            return

        body = {
            "event": event,
            "payload": payload or {},
            "deviceId": device_id,
        }
        headers = {"X-Realtime-Key": self._settings.realtime_notify_key}
        url = self._settings.realtime_url.rstrip("/") + "/internal/notify"

        try:
            with httpx.Client(timeout=self._settings.realtime_timeout_seconds) as client:
                response = client.post(url, json=body, headers=headers)
                if response.status_code >= 400:
                    logger.warning(
                        "Realtime notify failed (%s): %s",
                        response.status_code,
                        response.text[:300],
                    )
        except Exception as exc:  # noqa: BLE001 — never break API writes
            logger.warning("Realtime notify error: %s", exc)


_publisher: RealtimePublisher | None = None


def get_realtime_publisher() -> RealtimePublisher:
    global _publisher
    if _publisher is None:
        _publisher = RealtimePublisher()
    return _publisher
