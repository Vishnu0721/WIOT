"""Central activity logger: writes to a rotating file and publishes events
to subscribers (the GUI activity log) without depending on any UI toolkit.
"""

import logging
import threading
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parent / "agent.log"

_file_logger = logging.getLogger("wiot_agent")
_file_logger.setLevel(logging.DEBUG)
if not _file_logger.handlers:
    _handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    _file_logger.addHandler(_handler)


class ActivityLogger:
    """Process-wide singleton. Thread-safe: log() may be called from the
    collector thread, the webhook thread, or the GUI thread.
    """

    _instance = None
    _instance_lock = threading.Lock()

    def __new__(cls):
        with cls._instance_lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                instance._subscribers = []
                instance._sub_lock = threading.Lock()
                cls._instance = instance
        return cls._instance

    def subscribe(self, callback) -> None:
        """callback(timestamp: datetime, level: str, event: str, message: str)"""
        with self._sub_lock:
            self._subscribers.append(callback)

    def unsubscribe(self, callback) -> None:
        with self._sub_lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def log(self, level: str, event: str, message: str = "") -> None:
        timestamp = datetime.now()
        line = f"{event}: {message}" if message else event
        getattr(_file_logger, level.lower(), _file_logger.info)(line)

        with self._sub_lock:
            subscribers = list(self._subscribers)
        for callback in subscribers:
            try:
                callback(timestamp, level, event, message)
            except Exception:
                _file_logger.exception("Log subscriber raised an exception")


def get_logger() -> ActivityLogger:
    return ActivityLogger()
