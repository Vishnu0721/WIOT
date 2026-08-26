"""Central activity logger: writes to a rotating file and publishes events
to subscribers (the GUI activity log) without depending on any UI toolkit.
"""

import logging
import sys
import threading
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

def _log_path() -> Path:
    """Log beside the executable when frozen.

    Under PyInstaller `__file__` points inside the bundle's private
    directory, so the log would land somewhere the user never looks (and, in
    one-file mode, in a temp dir that is deleted on exit).
    """
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    try:
        base.mkdir(parents=True, exist_ok=True)
        probe = base / ".wiot-log-test"
        probe.touch()
        probe.unlink()
        return base / "agent.log"
    except OSError:
        # Read-only install location: fall back to the per-user data dir.
        from device_identity import DATA_DIR

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        return DATA_DIR / "agent.log"


LOG_PATH = _log_path()

_file_logger = logging.getLogger("wiot_agent")
_file_logger.setLevel(logging.DEBUG)
if not _file_logger.handlers:
    _handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    _file_logger.addHandler(_handler)


class ActivityLogger:
    """Process-wide singleton. Thread-safe: log() may be called from the
    collector thread, the command poller thread, or the GUI thread.
    """

    _instance = None
    _instance_lock = threading.Lock()

    def __new__(cls):
        with cls._instance_lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                instance._subscribers = []
                instance._sub_lock = threading.Lock()
                instance._throttled = {}
                instance._throttle_lock = threading.Lock()
                cls._instance = instance
        return cls._instance

    @staticmethod
    def _persist(timestamp: datetime, level: str, line: str) -> None:
        """Mirror the activity log into SQLite so history survives a restart.

        Imported lazily to keep the module import order simple, and wrapped
        because logging must never be able to take the agent down. Callers
        never pass secrets to log() — tokens are reported as "the token is
        missing/invalid", never by value — so nothing sensitive lands here.
        """
        try:
            import local_db

            store = local_db.get_store()
            if store.is_ready:
                store.log_activity(timestamp.isoformat(), level, line)
        except Exception:  # noqa: BLE001
            pass

    def subscribe(self, callback) -> None:
        """callback(timestamp: datetime, level: str, event: str, message: str)"""
        with self._sub_lock:
            self._subscribers.append(callback)

    def unsubscribe(self, callback) -> None:
        with self._sub_lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def log_throttled(self, level: str, event: str, message: str = "", interval: float = 60.0) -> None:
        """Log at most once per `interval` for a given event.

        Recurring conditions — an unreachable backend, a process the agent
        can never inspect — would otherwise write one line per collection
        cycle and bury everything else in the activity log.
        """
        now = time.monotonic()
        with self._throttle_lock:
            last = self._throttled.get(event, 0.0)
            if now - last < interval:
                return
            self._throttled[event] = now
        self.log(level, event, message)

    def reset_throttle(self, event: str | None = None) -> None:
        """Allow an event to log immediately again (e.g. after recovery)."""
        with self._throttle_lock:
            if event is None:
                self._throttled.clear()
            else:
                self._throttled.pop(event, None)

    def log(self, level: str, event: str, message: str = "") -> None:
        timestamp = datetime.now()
        line = f"{event}: {message}" if message else event
        getattr(_file_logger, level.lower(), _file_logger.info)(line)
        self._persist(timestamp, level, line)

        with self._sub_lock:
            subscribers = list(self._subscribers)
        for callback in subscribers:
            try:
                callback(timestamp, level, event, message)
            except Exception:
                _file_logger.exception("Log subscriber raised an exception")


def get_logger() -> ActivityLogger:
    return ActivityLogger()
