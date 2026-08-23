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

import asyncio
import threading
from datetime import datetime

import collector as collector_module
import command_channel as channel_module
import config
import enrollment
import local_db
import process_monitor
import webhook as webhook_module
from logger import get_logger

logger = get_logger()


class AgentRuntime:
    """Owns the collector and the webhook listener as one unit."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.cfg = config.load_config()
        self.status = "stopped"

        # Local storage comes up before anything can produce telemetry, so a
        # sample is never collected with nowhere durable to put it.
        self.store = local_db.get_store()
        if self.store.initialize():
            counts = self.store.counts()
            logger.log(
                "INFO",
                "Local database ready",
                f"{local_db.DB_PATH.name}: {counts['pending']} pending, {counts['total']} stored",
            )
        else:
            logger.log("ERROR", "Local database unavailable", self.store.last_error)

        self.collector = collector_module.TelemetryCollector(
            server_url=self.cfg["server_url"],
            device_token=config.get_device_token(),
            on_upload=self._on_upload,
            on_registered=self._on_registered,
            on_sample=self._on_sample,
        )
        self.webhook = webhook_module.WebhookServer(on_event=self._on_webhook_event)
        # The outbound half of command delivery: reaches this device even
        # when nothing on the network can reach its webhook.
        self.channel = channel_module.CommandChannel(
            on_event=self._on_webhook_event,
            on_state=self._on_channel_state,
        )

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
        self.channel_connected = False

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
        is a no-op, so opening the GUI twice cannot create a second loop.

        Enrollment runs first when this device has no token yet, on a worker
        thread so the GUI never blocks on the network.
        """
        with self._lock:
            if self.is_running:
                return False
            self.cfg = config.load_config()

        if not enrollment.is_enrolled():
            self.set_status("registering")
            ok = self._enroll_blocking()
            if not ok:
                self.set_status("error")
                return False

        with self._lock:
            token = config.get_device_token()
            cfg = dict(self.cfg)

        problem = config.validate_device_token(token)
        if problem:
            # Surfaced as a configuration error, never with the token value.
            logger.log("ERROR", "Configuration error", problem)
            self.last_error = problem
            self._emit("config_error", {"message": problem})

        self.collector.configure(
            interval=cfg["collection_interval"],
            enabled_metrics=cfg["enabled_metrics"],
            server_url=cfg["server_url"],
            device_token=token,
            webhook_url=cfg["webhook_url"],
        )
        # Starting a worker can mean stopping a previous one first, which
        # joins its thread — so, like stop(), this stays outside the lock that
        # thread needs to reach _emit(). See the note in stop().
        self.collector.start(
            cfg["collection_interval"],
            cfg["enabled_metrics"],
            cfg["webhook_url"],
        )
        self.start_webhook(cfg["webhook_url"])
        self.channel.start(cfg["server_url"])

        with self._lock:
            self.started_at = datetime.now()

        # Record the intent BEFORE announcing success. If the machine loses
        # power a moment from now, the fact that the agent was running has
        # already reached the disk.
        local_db.mark_started()

        self.set_status("syncing")
        self._emit("state", {"running": True})
        return True

    def _enroll_blocking(self) -> bool:
        """Run first-run enrollment on a worker thread and wait for it.

        Called from the GUI thread, so the network call must not run on it;
        asyncio.run inside a thread keeps this simple and avoids touching the
        collector's event loop, which does not exist yet at this point.
        """
        outcome: dict = {}

        def _worker():
            outcome["result"] = asyncio.run(
                enrollment.enroll(self.cfg["server_url"], self.cfg["webhook_url"])
            )

        thread = threading.Thread(target=_worker, name="wiot-enroll", daemon=True)
        thread.start()
        thread.join(timeout=45)

        result = outcome.get("result")
        if result is None:
            message = "Enrollment timed out"
            logger.log("ERROR", "Enrollment failed", message)
            self.last_error = message
            self._emit("enrollment", {"ok": False, "message": message})
            return False

        if not result.ok:
            logger.log("ERROR", "Enrollment failed", result.message)
            self.last_error = result.message
            self._emit("enrollment", {"ok": False, "message": result.message})
            return False

        self.last_error = ""
        self._emit("enrollment", {"ok": True, "message": result.message})
        return True

    def set_status(self, status: str) -> None:
        """Coarse lifecycle state for the UI: registering / syncing /
        connected / offline / error / stopped."""
        if status == self.status:
            return
        self.status = status
        self._emit("status", {"status": status})

    def stop(self) -> bool:
        """Stop every background worker: collection loop, webhook listener,
        and the retry/spool worker that lives inside the collector loop."""
        with self._lock:
            already_idle = not self.is_running and not self.webhook.is_running

        # Teardown deliberately runs OUTSIDE the lock. Stopping a worker means
        # joining its thread, and that thread may be inside _emit() waiting to
        # take this very lock to read the observer list. Holding it across the
        # join is a lock-ordering deadlock: the worker cannot finish until the
        # lock is released, and the lock is not released until the worker
        # finishes. It resolves only when the join times out, which is why
        # Stop used to sit there for the best part of ten seconds.
        self.collector.stop()
        self.stop_webhook()
        self.channel.stop()

        with self._lock:
            self.started_at = None
            self.registered = False
            self.channel_connected = False

        # A deliberate stop is the one and only thing that clears the
        # auto-resume intent — recorded even if the agent was already idle,
        # so pressing Stop always means "stay stopped after a reboot".
        local_db.mark_stopped()
        if already_idle:
            return False

        self.set_status("stopped")
        logger.log("INFO", "Agent stopped", "Telemetry, webhook and command channel stopped")
        self._emit("state", {"running": False})
        return True

    def start_webhook(self, url: str) -> None:
        self.webhook.start(url)

    def stop_webhook(self) -> None:
        if self.webhook.is_running:
            self.webhook.stop()
            logger.log("INFO", "Webhook listener stopped")

    def shutdown(self) -> None:
        """Final teardown on application exit.

        Deliberately does NOT touch should_auto_resume. Exiting the tray app,
        logging off and Windows shutting down all land here, and none of them
        mean "the operator wants telemetry to stay off". Only stop() records
        that intent.
        """
        self.collector.stop()
        if self.webhook.is_running:
            self.webhook.stop()
        self.channel.stop()

    # -- configuration passthrough --

    def apply_config(self, cfg: dict) -> None:
        """Persist and hot-apply settings without restarting the agent."""
        with self._lock:
            previous_server = self.cfg.get("server_url")
            self.cfg = cfg
            config.save_config(cfg)
            self.collector.configure(
                interval=cfg["collection_interval"],
                enabled_metrics=cfg["enabled_metrics"],
                server_url=cfg["server_url"],
                device_token=config.get_device_token(),
                webhook_url=cfg["webhook_url"],
            )

        # The channel dials one fixed URL for the life of a connection, so
        # pointing the agent at a different backend has to redial — which
        # joins the old channel thread, so it must happen outside the lock
        # (see stop()). Redialling on every settings save would drop a
        # healthy connection for nothing, hence the server_url comparison.
        if cfg["server_url"] != previous_server and self.channel.is_running:
            self.channel.start(cfg["server_url"])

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
            pending = self.collector.queue_size
            self.set_status("syncing" if pending else "connected")
        else:
            self.last_error = message
            self.set_status("error" if "token" in message.lower() else "offline")
        self._emit("upload", {"when": when, "ok": ok, "message": message})

    def _on_registered(self, ok: bool, message: str) -> None:
        self.registered = ok
        self._emit("registered", {"ok": ok, "message": message})

    def _on_channel_state(self, connected: bool, detail: str) -> None:
        self.channel_connected = connected
        self._emit("channel", {"connected": connected, "detail": detail})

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
            "channel_connected": self.channel.is_connected,
            "should_auto_resume": local_db.should_auto_resume(),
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
