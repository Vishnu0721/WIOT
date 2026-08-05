"""Background telemetry collection loop.

Runs in its own thread with its own asyncio event loop so the Qt GUI thread
is never blocked. The collection interval and enabled-metrics set can be
changed at any time via configure(); a running loop picks up the change
within one second.
"""

import asyncio
import threading
from datetime import datetime

import config
import metrics
from logger import get_logger

logger = get_logger()


class TelemetryCollector:
    def __init__(self, on_upload=None):
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None
        self._lock = threading.Lock()
        self._interval = 5
        self._enabled_metrics: dict = {}
        self._mongo_client = None
        self._mongo_collection = None
        self.on_upload = on_upload  # callback(when: datetime, success: bool)

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def configure(self, interval: int, enabled_metrics: dict) -> None:
        with self._lock:
            self._interval = max(1, int(interval))
            self._enabled_metrics = dict(enabled_metrics)

    def start(self, interval: int, enabled_metrics: dict) -> None:
        if self.is_running:
            return
        self.configure(interval, enabled_metrics)
        self._thread = threading.Thread(target=self._run, name="wiot-collector", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._loop and self._stop_event:
            self._loop.call_soon_threadsafe(self._stop_event.set)
        if self._thread:
            self._thread.join(timeout=10)
        self._thread = None

    # -- internals: everything below runs on the collector thread --

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._stop_event = asyncio.Event()
        try:
            self._loop.run_until_complete(self._collect_forever())
        finally:
            if self._mongo_client is not None:
                self._mongo_client.close()
                self._mongo_client = None
                self._mongo_collection = None
            self._loop.close()

    def _get_mongo_collection(self):
        if self._mongo_collection is None:
            from pymongo import MongoClient

            self._mongo_client = MongoClient(config.MONGODB_URI, serverSelectionTimeoutMS=5000)
            self._mongo_collection = self._mongo_client[config.DATABASE_NAME][config.COLLECTION_NAME]
        return self._mongo_collection

    async def _collect_forever(self) -> None:
        logger.log("INFO", "Agent Started", f"Collecting every {self._interval}s")
        while not self._stop_event.is_set():
            with self._lock:
                interval = self._interval
                enabled = dict(self._enabled_metrics)
            await self._tick(enabled)
            await self._interruptible_sleep(interval)
        logger.log("INFO", "Agent Stopped", "Telemetry collection stopped")

    async def _tick(self, enabled: dict) -> None:
        try:
            data = await metrics.collect_metrics(enabled)
            data["device_name"] = config.get_device_name()
            data["timestamp"] = datetime.utcnow()
            await asyncio.to_thread(self._get_mongo_collection().insert_one, data)
            logger.log("INFO", "Telemetry Uploaded", f"{len(data)} fields uploaded")
            if self.on_upload:
                self.on_upload(datetime.now(), True)
        except Exception as e:
            logger.log("ERROR", "Upload Failed", str(e))
            if self.on_upload:
                self.on_upload(datetime.now(), False)

    async def _interruptible_sleep(self, total_seconds: int) -> None:
        waited = 0.0
        while waited < total_seconds and not self._stop_event.is_set():
            step = min(1.0, total_seconds - waited)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=step)
            except asyncio.TimeoutError:
                pass
            waited += step
