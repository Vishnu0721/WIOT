"""Background telemetry collection loop.

Runs in its own thread with its own asyncio event loop so the Qt GUI thread
is never blocked. The collection interval, enabled-metrics set, and server
credentials can all be changed at any time via configure(); a running loop
picks the change up within one second.

Uploads go to the backend over HTTP via TelemetryClient. The agent holds no
database driver and no MongoDB connection string.
"""

import asyncio
import threading
from datetime import datetime, timezone

import local_db
import metrics
import process_monitor
from device_identity import get_device_id
from logger import get_logger
from local_db import MAX_LOCAL_TELEMETRY
from telemetry_client import TelemetryClient

logger = get_logger()

# Undelivered telemetry lives in SQLite, not memory, so it survives a
# restart of the agent or of Windows. Uploads go out oldest-first in bounded
# batches so catching up after an outage never stalls live collection.
UPLOAD_BATCH = 25
FLUSH_BATCHES_PER_TICK = 4


class TelemetryCollector:
    def __init__(self, server_url: str, device_token: str, on_upload=None, on_registered=None,
                 on_sample=None):
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None
        self._lock = threading.Lock()

        self._interval = 5
        self._enabled_metrics: dict = {}
        self._webhook_url = ""
        self._registered = False
        self._last_failure = ""
        self.store = local_db.get_store()

        # Upload counters, read by the dashboard. Plain int reads/writes are
        # atomic under CPython, so the GUI can poll these without a lock.
        self.uploads_ok = 0
        self.uploads_failed = 0

        self.client = TelemetryClient(server_url, device_token)
        self.on_upload = on_upload          # callback(when: datetime, ok: bool, message: str)
        self.on_registered = on_registered  # callback(ok: bool, message: str)
        self.on_sample = on_sample          # callback(payload: dict) - every collection

    @property
    def queue_size(self) -> int:
        """Samples on disk still waiting to be delivered."""
        return self.store.counts()["pending"]

    @property
    def success_rate(self) -> int:
        total = self.uploads_ok + self.uploads_failed
        return 100 if total == 0 else round(self.uploads_ok * 100 / total)

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def configure(
        self,
        interval: int | None = None,
        enabled_metrics: dict | None = None,
        server_url: str | None = None,
        device_token: str | None = None,
        webhook_url: str | None = None,
    ) -> None:
        with self._lock:
            if interval is not None:
                self._interval = max(1, int(interval))
            if enabled_metrics is not None:
                self._enabled_metrics = dict(enabled_metrics)
            if webhook_url is not None:
                self._webhook_url = webhook_url
            if server_url is not None or device_token is not None:
                self.client.update(
                    server_url if server_url is not None else self.client.server_url,
                    device_token if device_token is not None else self.client.device_token,
                )
                # New endpoint or credentials: re-register on the next tick.
                self._registered = False

    def start(self, interval: int, enabled_metrics: dict, webhook_url: str = "") -> None:
        if self.is_running:
            return
        self.configure(interval=interval, enabled_metrics=enabled_metrics, webhook_url=webhook_url)
        self._thread = threading.Thread(target=self._run, name="wiot-collector", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Idempotent: safe to call when never started, already stopped, or
        when the loop has already finished on its own."""
        loop, stop_event = self._loop, self._stop_event
        if loop is not None and stop_event is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(stop_event.set)
            except RuntimeError:
                # The loop closed between the check and the call.
                pass
        if self._thread:
            self._thread.join(timeout=10)
            if self._thread.is_alive():
                # The join timed out — a tick can legitimately be mid-scan.
                # Keep the handle: dropping it would make is_running False
                # while a collector is still going, and the next start()
                # would happily run a second one alongside it.
                logger.log("WARNING", "Collector still stopping",
                           "The collection loop did not finish within 10s")
                return
        self._thread = None
        self._loop = None
        self._stop_event = None

    # -- internals: everything below runs on the collector thread --

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        stop_event = asyncio.Event()
        self._loop = loop
        self._stop_event = stop_event
        try:
            # The event is passed down rather than read off `self` inside the
            # loop. If a previous run's thread outlives its stop() (its join
            # can time out during a slow process scan), the attribute already
            # points at the NEW run's event, and awaiting an event bound to a
            # different loop raises. Each run therefore holds its own.
            loop.run_until_complete(self._collect_forever(stop_event))
        finally:
            loop.close()

    async def _collect_forever(self, stop_event: asyncio.Event) -> None:
        with self._lock:
            interval = self._interval
        logger.log("INFO", "Agent started", f"Collecting every {interval}s")

        # Establish the per-process CPU baseline before the first upload,
        # otherwise every process would report 0% in that first document.
        await asyncio.to_thread(process_monitor.prime)

        while not stop_event.is_set():
            with self._lock:
                interval = self._interval
                enabled = dict(self._enabled_metrics)
                webhook_url = self._webhook_url
                registered = self._registered

            if not registered:
                await self._register(webhook_url)

            await self._tick(enabled, stop_event)
            await self._interruptible_sleep(stop_event)

        logger.log("INFO", "Agent stopped", "Telemetry collection stopped")

    async def _register(self, webhook_url: str) -> None:
        result = await self.client.register(webhook_url)
        if result.ok:
            with self._lock:
                self._registered = True
            logger.log("INFO", "Device registered", get_device_id())
        else:
            logger.log("WARNING", "Device registration failed", result.message)
        if self.on_registered:
            self.on_registered(result.ok, result.message)

    async def _tick(self, enabled: dict, stop_event: asyncio.Event) -> None:
        # Collection is the slow part of a cycle — a full process-table scan,
        # and a network ping that waits out its own timeout. Awaiting it
        # outright would make Stop wait for the whole tick, which is most of
        # the delay a user feels after clicking it. Race it against the stop
        # request instead and abandon the sample if the agent is stopping:
        # one skipped reading is a fair price for a responsive Stop.
        collect = asyncio.ensure_future(metrics.collect_metrics(enabled))
        stopping = asyncio.ensure_future(stop_event.wait())
        try:
            await asyncio.wait({collect, stopping}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stopping.cancel()

        if not collect.done():
            # The worker thread behind the scan cannot be cancelled, but it
            # finishes on its own shortly and its result is simply dropped.
            collect.cancel()
            return

        try:
            payload = collect.result()
        except asyncio.CancelledError:
            return
        except Exception as e:
            # A collector bug must not kill the loop; report and retry later.
            logger.log("ERROR", "Metric collection failed", str(e))
            return

        payload["device_id"] = get_device_id()
        payload["timestamp"] = datetime.now(timezone.utc).isoformat()

        # Report the sample before attempting upload, so the dashboard shows
        # live readings even while the backend is unreachable.
        if self.on_sample:
            self.on_sample(dict(payload))

        # Durably record the sample *before* attempting to send it. If the
        # process dies mid-upload the sample is still on disk and will be
        # retried; nothing is ever only in memory.
        row_id = await asyncio.to_thread(self.store.save_telemetry, payload)
        if row_id is None:
            logger.log_throttled(
                "ERROR", "Local storage unavailable", self.store.last_error or "could not save sample"
            )

        result = await self._upload_pending(stop_event)
        when = datetime.now()

        if result.ok:
            if self._last_failure:
                # Recovery is worth a line even though routine successes are
                # throttled; re-arm the throttles for the next outage.
                logger.log("INFO", "Backend reachable again")
                logger.reset_throttle()
                self._last_failure = ""
        else:
            with self._lock:
                self._registered = False
            event = "Configuration error" if result.config_error else "Backend unavailable"
            if result.message != self._last_failure:
                # First occurrence of a new problem always logs; repeats of
                # the same message are throttled so an outage cannot flood.
                logger.log("ERROR", event, result.message)
                self._last_failure = result.message
            else:
                logger.log_throttled("ERROR", event, result.message, interval=60.0)

        await asyncio.to_thread(self._enforce_retention)

        if self.on_upload:
            self.on_upload(when, result.ok, result.message)

    async def _upload_pending(self, stop_event: asyncio.Event):
        """Send unsent samples oldest-first, marking each uploaded only after
        the backend confirms it.

        Returns the result of the last attempt so the caller can report the
        current connection state.
        """
        from telemetry_client import TelemetryResult

        last = TelemetryResult(True, None, "ok")
        sent = 0
        had_backlog = False

        for _ in range(FLUSH_BATCHES_PER_TICK):
            if stop_event.is_set():
                break
            batch = await asyncio.to_thread(self.store.pending, UPLOAD_BATCH)
            if not batch:
                break
            if len(batch) > 1:
                had_backlog = True

            delivered: list[int] = []
            for row_id, payload in batch:
                if stop_event.is_set():
                    break
                result = await self.client.send_telemetry(payload)
                last = result
                if not result.ok:
                    # Stop at the first failure: the backend is down or the
                    # token is bad, and hammering it with the rest helps
                    # nobody. Everything undelivered stays uploaded = 0.
                    await asyncio.to_thread(self.store.mark_attempted, [row_id])
                    self.uploads_failed += 1
                    break
                delivered.append(row_id)
                self.uploads_ok += 1

            if delivered:
                await asyncio.to_thread(self.store.mark_uploaded, delivered)
                sent += len(delivered)
            if not last.ok or len(batch) < UPLOAD_BATCH:
                break

        if sent:
            if had_backlog:
                pending = await asyncio.to_thread(self.store.counts)
                logger.log(
                    "INFO",
                    "Telemetry retry succeeded",
                    f"Delivered {sent} stored sample(s); {pending['pending']} still pending",
                )
            else:
                logger.log_throttled("INFO", "Telemetry uploaded successfully", interval=30.0)
        return last

    def _enforce_retention(self) -> None:
        removed_uploaded, removed_unsent = self.store.prune(MAX_LOCAL_TELEMETRY)
        if removed_unsent:
            # Dropping unsent telemetry is data loss; say so plainly.
            logger.log_throttled(
                "WARNING",
                "Local telemetry limit reached",
                f"Discarded {removed_unsent} unsent sample(s) to stay within "
                f"{MAX_LOCAL_TELEMETRY} rows",
                interval=300.0,
            )
        elif removed_uploaded:
            logger.log_throttled(
                "INFO",
                "Local telemetry pruned",
                f"Removed {removed_uploaded} already-uploaded sample(s)",
                interval=300.0,
            )

    async def _interruptible_sleep(self, stop_event: asyncio.Event) -> None:
        """Wait out the collection interval, re-reading it every second.

        Re-reading matters: if the interval is lowered while we are already
        sleeping (3600s down to 5s, say), a snapshot taken at call time would
        make the user wait out the old value. Checking each second means a
        change applies within ~1s in either direction.
        """
        waited = 0.0
        while not stop_event.is_set():
            with self._lock:
                target = self._interval
            if waited >= target:
                return
            step = min(1.0, target - waited)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=step)
                return  # stop requested
            except asyncio.TimeoutError:
                pass
            waited += step
