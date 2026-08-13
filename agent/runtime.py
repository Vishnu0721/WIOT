"""Agent runtime — the background service, independent of any window.

The GUI observes and controls this object; it does not own it. Closing the
main window destroys the widgets, not the runtime, so telemetry collection,
the webhook listener, offline buffering and command execution all keep
running. Reopening the window attaches a fresh view to the same runtime,
which is why the reopened UI shows live state rather than a stale snapshot.

Exactly one runtime exists per process (see `get_runtime`), and
single_instance.py ensures exactly one process — together that guarantees a
device never runs two telemetry loops or two webhook servers.
"""

import threading
from datetime import datetime

import collector as collector_module
import config
import process_monitor
import webhook as webhook_module
from logger import get_logger

logger = get_logger()


class AgentRuntime:
    """Owns the collector and the webhook listener as one unit."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.cfg = config.load_config()

        self.collector = collector_module.TelemetryCollector(
            server_url=self.cfg["server_url"],
            device_token=config.get_device_token(),
            on_upload=self._on_upload,
            on_registered=self._on_registered,
            on_sample=self._on_sample,
        )
        self.webhook = webhook_module.WebhookServer(on_event=self._on_webhook_event)

        # Latest observed state, so a newly opened window can render the
        # truth immediately instead of waiting for the next collection tick.
        self.last_sample: dict = {}
        self.last_upload_at: datetime | None = None
        self.last_upload_ok: bool | None = None
        self.last_error: str = ""
        self.last_command: str = ""
        self.last_command_at: str = ""
        self.started_at: datetime | None = None
        self.registered = False

        # GUI callbacks; replaced whenever a window attaches.
        self._observers: list = []

    # -- observer plumbing --

    def subscribe(self, callback) -> None:
        """callback(event: str, payload: dict)"""
        with self._lock:
            if callback not in self._observers:
                self._observers.append(callback)

    def unsubscribe(self, callback) -> None:
        with self._lock:
            if callback in self._observers:
                self._observers.remove(callback)

    def _emit(self, event: str, payload: dict) -> None:
        with self._lock:
            observers = list(self._observers)
        for callback in observers:
            try:
                callback(event, payload)
            except Exception:  # noqa: BLE001 - a broken view must not kill the agent
                logger.log("ERROR", "GUI update failed", f"while handling '{event}'")

    # -- lifecycle --

    @property
    def is_running(self) -> bool:
        return self.collector.is_running

    @property
    def webhook_running(self) -> bool:
        return self.webhook.is_running and not self.webhook.last_error

    def start(self) -> bool:
        """Start telemetry + webhook. Idempotent: a second call while running
        is a no-op, so opening the GUI twice cannot create a second loop."""
        with self._lock:
            if self.is_running:
                return False

            self.cfg = config.load_config()
            token = config.get_device_token()
            problem = config.validate_device_token(token)
            if problem:
                # Surfaced as a configuration error, never with the token value.
                logger.log("ERROR", "Configuration error", problem)
                self.last_error = problem
                self._emit("config_error", {"message": problem})

            self.collector.configure(
                interval=self.cfg["collection_interval"],
                enabled_metrics=self.cfg["enabled_metrics"],
                server_url=self.cfg["server_url"],
                device_token=token,
                webhook_url=self.cfg["webhook_url"],
            )
            self.collector.start(
                self.cfg["collection_interval"],
                self.cfg["enabled_metrics"],
                self.cfg["webhook_url"],
            )
            self.start_webhook(self.cfg["webhook_url"])
            self.started_at = datetime.now()

        self._emit("state", {"running": True})
        return True

    def stop(self) -> bool:
        """Stop every background worker: collection loop, webhook listener,
        and the retry/spool worker that lives inside the collector loop."""
        with self._lock:
            if not self.is_running and not self.webhook.is_running:
                return False
            self.collector.stop()
            self.stop_webhook()
            self.started_at = None
            self.registered = False

        logger.log("INFO", "Agent stopped", "Telemetry and webhook stopped")
        self._emit("state", {"running": False})
        return True

    def start_webhook(self, url: str) -> None:
        self.webhook.start(url)

    def stop_webhook(self) -> None:
        if self.webhook.is_running:
            self.webhook.stop()
            logger.log("INFO", "Webhook listener stopped")

    def shutdown(self) -> None:
        """Final teardown on application exit."""
        self.collector.stop()
        if self.webhook.is_running:
            self.webhook.stop()

    # -- configuration passthrough --

    def apply_config(self, cfg: dict) -> None:
        """Persist and hot-apply settings without restarting the agent."""
        with self._lock:
            self.cfg = cfg
            config.save_config(cfg)
            self.collector.configure(
                interval=cfg["collection_interval"],
                enabled_metrics=cfg["enabled_metrics"],
                server_url=cfg["server_url"],
                device_token=config.get_device_token(),
                webhook_url=cfg["webhook_url"],
            )

    def uptime_seconds(self) -> int:
        if self.started_at is None:
            return 0
        return int((datetime.now() - self.started_at).total_seconds())

    # -- collector/webhook callbacks (background threads) --

    def _on_sample(self, payload: dict) -> None:
        self.last_sample = payload
        self._emit("sample", payload)

    def _on_upload(self, when: datetime, ok: bool, message: str) -> None:
        self.last_upload_ok = ok
        if ok:
            self.last_upload_at = when
            self.last_error = ""
        else:
            self.last_error = message
        self._emit("upload", {"when": when, "ok": ok, "message": message})

    def _on_registered(self, ok: bool, message: str) -> None:
        self.registered = ok
        self._emit("registered", {"ok": ok, "message": message})

    def _on_webhook_event(self, event_type: str, command: str) -> None:
        if event_type == "command_received":
            self.last_command = command
            self.last_command_at = datetime.now().strftime("%H:%M:%S")
        self._emit("command", {"type": event_type, "command": command})

    # -- stats for the dashboard --

    def stats(self) -> dict:
        return {
            "running": self.is_running,
            "webhook_running": self.webhook_running,
            "queue_size": self.collector.queue_size,
            "uploads_ok": self.collector.uploads_ok,
            "uploads_failed": self.collector.uploads_failed,
            "success_rate": self.collector.success_rate,
            "uptime": self.uptime_seconds(),
            "cpu_count": process_monitor.cpu_count(),
        }


_runtime: AgentRuntime | None = None
_runtime_lock = threading.Lock()


def get_runtime() -> AgentRuntime:
    """The one runtime for this process."""
    global _runtime
    with _runtime_lock:
        if _runtime is None:
            _runtime = AgentRuntime()
        return _runtime
