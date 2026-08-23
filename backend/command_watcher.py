"""Continuous watcher over wiot.portal_commands.

The Unified Web Platform inserts a document and expects the command to reach
the device. Nothing calls this backend to say so, so the backend watches the
collection itself, for the whole life of the process.

Two ways to watch, in order of preference:

* **Change stream** — the collection tells us the instant a document is
  inserted or updated into `pending`. Near-zero latency, near-zero load.
  Requires a replica set or a sharded cluster (Atlas is one).
* **Polling** — a short-interval query for pending documents. Used when the
  deployment is a standalone mongod, which cannot produce a change stream at
  all. Also the automatic fallback if a change stream fails at runtime.

Both feed the same `_dispatch_pending()`, so behaviour does not depend on
which one is active; the only difference is how quickly a new document is
noticed.

**Duplicate dispatch** is prevented by the claim in `_claim()`: a command is
moved out of `pending` with a single atomic findAndModify, and only the
caller that won that write dispatches it. A change-stream event and a poll
tick can therefore both see the same document with no consequence, and so
can two backend processes.

**Nothing is ever busy-waited.** The change stream blocks in the driver; the
poller sleeps on an event that a stop request sets, so shutdown is immediate
rather than "after the current sleep".
"""

import asyncio
import logging
import os
from datetime import datetime, timezone

from pymongo.errors import OperationFailure, PyMongoError

from backend import database, ws_manager

logger = logging.getLogger("wiot.backend")

# How often the polling fallback looks for work. One second is responsive
# enough that an operator does not notice the difference from a change
# stream, and cheap because the query is index-covered.
POLL_INTERVAL = float(os.getenv("COMMAND_POLL_INTERVAL", "1.0"))

# How long to wait before reconnecting a failed watch. Short enough that a
# brief MongoDB blip is invisible, long enough not to hammer a cluster that
# is genuinely down.
RECONNECT_DELAY = float(os.getenv("COMMAND_WATCH_RECONNECT_DELAY", "5.0"))

# Commands claimed but never resolved — the backend died mid-dispatch — are
# returned to pending after this long, so a crash cannot strand a command in
# `dispatching` forever.
CLAIM_TIMEOUT = float(os.getenv("COMMAND_CLAIM_TIMEOUT", "180.0"))

# Backstop sweep. Covers the one case neither trigger can see: a command left
# pending because its device was offline, where what changes is an agent
# reconnecting rather than anything in the database. notify() normally beats
# this to it; the sweep is what makes correctness not depend on that.
SWEEP_INTERVAL = float(os.getenv("COMMAND_SWEEP_INTERVAL", "15.0"))

# Statuses. `pending` and the field names around it are the platform's
# contract and are not ours to rename.
STATUS_PENDING = "pending"
STATUS_DISPATCHING = "dispatching"
STATUS_SENT = "sent"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"

MAX_BATCH = 50


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CommandWatcher:
    """Owns the background task. One per backend process."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()

        self.mode = "stopped"          # change_stream | polling | stopped
        self.last_error = ""
        self.dispatched = 0
        self.failed = 0
        self.deferred = 0              # agent offline; left pending on purpose

    # -- lifecycle --

    @property
    def is_running(self) -> bool:
        return bool(self._task and not self._task.done())

    async def start(self) -> None:
        if self.is_running:
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="wiot-command-watcher")
        logger.info("Command watcher started on %s.%s",
                    database.DATABASE_NAME, database.PORTAL_COMMANDS_COLLECTION)

    async def stop(self) -> None:
        """Cancel the watcher and wait for it. Called from the app lifespan,
        so an interrupted deploy does not leave a task writing to a database
        connection that is about to be closed."""
        self._stop.set()
        self._wake.set()
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception as e:  # noqa: BLE001 - shutdown must not raise
            logger.warning("Command watcher stopped with an error: %s", e)
        self.mode = "stopped"
        logger.info("Command watcher stopped")

    def notify(self) -> None:
        """Wake the poller immediately.

        Called when this process itself enqueues a command, so a command
        submitted through the API is dispatched without waiting out a poll
        interval. Safe to call from any coroutine on this loop.
        """
        self._wake.set()

    # -- the supervisor --

    async def _run(self) -> None:
        """Run the dispatch loop and the trigger source side by side.

        Splitting them is what makes the two watch modes interchangeable:
        the change stream and the poller do nothing but say "there may be
        work now", and one dispatch loop does the work. It also means
        notify() — an agent reconnecting, a command queued through the API —
        is honoured identically whichever mode is active.
        """
        dispatcher = asyncio.create_task(self._dispatch_loop(), name="wiot-command-dispatch")
        try:
            await self._trigger_loop()
        finally:
            dispatcher.cancel()
            try:
                await dispatcher
            except asyncio.CancelledError:
                pass

    async def _trigger_loop(self) -> None:
        """Keep a watch alive forever, reconnecting on any failure."""
        while not self._stop.is_set():
            try:
                if await self._change_streams_available():
                    await self._watch_change_stream()
                else:
                    await self._poll_forever()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - any failure means "reconnect"
                self.last_error = f"{type(e).__name__}: {e}"
                logger.warning("Command watcher lost its connection (%s); retrying in %.0fs",
                               self.last_error, RECONNECT_DELAY)
                self.mode = "reconnecting"
                await self._sleep(RECONNECT_DELAY)

    async def _dispatch_loop(self) -> None:
        """Dispatch whenever woken, and sweep periodically regardless.

        The periodic sweep is not redundant with the triggers. A command can
        be pending for a reason that produces no database event at all — the
        device was simply offline — and the thing that changes is an agent
        reconnecting, not a document. notify() covers that case promptly;
        the sweep is the backstop for anything neither mechanism noticed.
        """
        # A restarted backend may inherit commands the previous one claimed
        # and never finished, plus anything queued while it was down.
        await self._safely(self._reclaim_stale)
        await self._safely(self._dispatch_pending)

        while not self._stop.is_set():
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=SWEEP_INTERVAL)
            except asyncio.TimeoutError:
                # Periodic sweep: also the moment to clean up stale claims.
                await self._safely(self._reclaim_stale)
            if self._stop.is_set():
                return
            await self._safely(self._dispatch_pending)

    async def _safely(self, coro_fn) -> None:
        """Run one database step, surviving a failure.

        The dispatch loop must outlive a transient MongoDB error: if it died,
        nothing would restart it and commands would stop being delivered even
        though the trigger loop was happily reconnecting.
        """
        try:
            await coro_fn()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            self.last_error = f"{type(e).__name__}: {e}"
            logger.warning("Command dispatch step failed (%s); continuing", self.last_error)
            await self._sleep(RECONNECT_DELAY)

    async def _sleep(self, seconds: float) -> None:
        """Sleep unless stopped first — no busy loop, no shutdown lag."""
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    # -- change stream --

    async def _change_streams_available(self) -> bool:
        """Ask the deployment whether it can produce a change stream.

        A standalone mongod reports no `setName` and no shard role; opening a
        change stream against one fails with an error that looks like a bug
        unless you know to expect it, so check first and say so plainly.
        """
        try:
            info = await database.connect().admin.command("hello")
        except PyMongoError as e:
            raise ConnectionError(f"MongoDB unreachable: {e}") from e

        replica_set = info.get("setName")
        sharded = info.get("msg") == "isdbgrid"
        if replica_set or sharded:
            return True

        logger.info(
            "MongoDB is a standalone deployment, which cannot serve change "
            "streams; the command watcher will poll every %.1fs instead.",
            POLL_INTERVAL,
        )
        return False

    async def _watch_change_stream(self) -> None:
        """Block on the change stream, dispatching as documents arrive."""
        pipeline = [{
            "$match": {
                "$or": [
                    {"operationType": "insert"},
                    {"operationType": {"$in": ["update", "replace"]}},
                ]
            }
        }]
        try:
            # try_next() rather than next(): next() blocks until something
            # arrives, and wrapping it in wait_for to stay responsive to
            # shutdown cancels the in-flight getMore, which leaves the cursor
            # busy server-side and makes the very next read fail with
            # CursorInUse. try_next returns None when there is nothing yet,
            # so the loop can check for a stop request without cancelling
            # anything the driver is in the middle of.
            async with database.portal_commands().watch(
                pipeline, full_document="updateLookup", max_await_time_ms=1000
            ) as stream:
                self.mode = "change_stream"
                self.last_error = ""
                logger.info("Command watcher is using a MongoDB change stream")

                while not self._stop.is_set() and stream.alive:
                    change = await stream.try_next()
                    if change is None:
                        continue

                    document = change.get("fullDocument")
                    if document and document.get("status") == STATUS_PENDING:
                        # Hand off rather than dispatching here: keeping this
                        # loop short means the cursor is read again promptly
                        # and cannot fall behind while a slow command runs.
                        self._wake.set()

        except OperationFailure as e:
            # $changeStream unsupported, or the user lacks changeStream
            # privileges. Either way polling still works, so degrade rather
            # than leaving commands undelivered.
            logger.warning(
                "Change stream unavailable (%s); falling back to polling every %.1fs",
                e, POLL_INTERVAL,
            )
            await self._poll_forever()

    # -- polling fallback --

    async def _poll_forever(self) -> None:
        """Nudge the dispatch loop once per interval.

        Sleeping rather than spinning: an idle backend costs one indexed
        query per interval and nothing else.
        """
        self.mode = "polling"
        self.last_error = ""
        while not self._stop.is_set():
            self._wake.set()
            await self._sleep(POLL_INTERVAL)

    # -- dispatch --

    async def _dispatch_pending(self) -> None:
        """Dispatch every pending command whose device is connected."""
        cursor = database.portal_commands().find(
            {"status": STATUS_PENDING}
        ).sort("createdAt", 1).limit(MAX_BATCH)

        async for document in cursor:
            if self._stop.is_set():
                return
            await self._try_dispatch(document)

    async def _try_dispatch(self, document: dict) -> None:
        device_id = document.get("deviceId")
        command_key = document.get("id") or document.get("_id")

        if not device_id:
            await self._finish(document, STATUS_FAILED, False,
                               "Command has no deviceId; nothing to send it to")
            return

        connection = ws_manager.manager.get(device_id)
        if connection is None:
            # The device is offline. This is not an error and not a failure:
            # the command stays exactly as it is and will be picked up the
            # moment that agent reconnects.
            self.deferred += 1
            logger.debug("Command %s left pending: %s is not connected", command_key, device_id)
            return

        claimed = await self._claim(document)
        if claimed is None:
            # Someone else got there first — another poll tick, a change
            # stream event, or another backend process. Nothing to do.
            return

        payload = _payload_from_document(claimed)
        try:
            result = await connection.send_command(str(command_key), payload)
        except asyncio.TimeoutError:
            await self._finish(claimed, STATUS_PENDING, False,
                               "Agent did not report a result in time; will retry")
            return
        except Exception as e:  # noqa: BLE001 - connection died mid-flight
            # Put it back: the agent may never have received it, and a
            # command that was silently dropped is worse than one retried.
            await self._finish(claimed, STATUS_PENDING, False,
                               f"Delivery failed ({type(e).__name__}); will retry")
            return

        success = bool(result.get("success"))
        message = str(result.get("message", ""))
        self.dispatched += 1
        if not success:
            self.failed += 1
        await self._finish(claimed, STATUS_COMPLETED if success else STATUS_FAILED,
                           success, message)

    async def _claim(self, document: dict) -> dict | None:
        """Atomically move one pending command to `dispatching`.

        This single findAndModify is what makes duplicate dispatch
        impossible: the update is conditional on the document still being
        pending, so exactly one caller can ever win it.
        """
        query = {"_id": document["_id"], "status": STATUS_PENDING}
        update = {"$set": {"status": STATUS_DISPATCHING, "dispatchedAt": _utcnow()}}
        return await database.portal_commands().find_one_and_update(
            query, update, return_document=True
        )

    async def _finish(self, document: dict, status: str, success: bool, message: str) -> None:
        """Record the outcome on the command document.

        Only `status` and the result fields are written. Every field the
        platform owns — id, deviceId, type, requestedBy, createdAt, note —
        is left exactly as it was found.
        """
        update = {
            "status": status,
            "result": {"success": success, "message": message, "at": _utcnow()},
        }
        if status in (STATUS_COMPLETED, STATUS_FAILED):
            update["completedAt"] = _utcnow()

        unset = {}
        if status == STATUS_PENDING:
            # Returned to the queue: clear the claim so the next attempt is
            # not mistaken for a stale one.
            unset["dispatchedAt"] = ""

        change: dict = {"$set": update}
        if unset:
            change["$unset"] = unset

        try:
            await database.portal_commands().update_one({"_id": document["_id"]}, change)
        except PyMongoError as e:
            logger.warning("Could not record the outcome of command %s: %s",
                           document.get("id") or document.get("_id"), e)

    async def _reclaim_stale(self) -> None:
        """Return commands stuck in `dispatching` to `pending`.

        A backend that crashed between claiming and finishing leaves them
        behind. Without this they would sit in `dispatching` forever, which
        looks to an operator exactly like a command that was delivered.
        """
        cutoff = _utcnow().timestamp() - CLAIM_TIMEOUT
        cutoff_dt = datetime.fromtimestamp(cutoff, tz=timezone.utc)
        try:
            result = await database.portal_commands().update_many(
                {"status": STATUS_DISPATCHING, "dispatchedAt": {"$lt": cutoff_dt}},
                {"$set": {"status": STATUS_PENDING}, "$unset": {"dispatchedAt": ""}},
            )
        except PyMongoError as e:
            logger.warning("Could not reclaim stale commands: %s", e)
            return
        if result.modified_count:
            logger.info("Returned %d stalled command(s) to pending", result.modified_count)

    def stats(self) -> dict:
        return {
            "running": self.is_running,
            "mode": self.mode,
            "dispatched": self.dispatched,
            "failed": self.failed,
            "deferred_offline": self.deferred,
            "last_error": self.last_error,
            "poll_interval": POLL_INTERVAL,
        }


# Envelope fields belong to the request record, not to the action. They are
# read, never rewritten, and never forwarded as command arguments.
_ENVELOPE_KEYS = {"id", "_id", "deviceId", "device_id", "type", "status",
                  "requestedBy", "createdAt", "updatedAt", "note", "result",
                  "dispatchedAt", "completedAt"}

# Command types the platform may use that map onto an agent command with a
# different name. Unknown types are passed through untouched and rejected by
# the agent's guardrails — this table cannot be used to reach anything that
# is not already allowlisted there.
_TYPE_ALIASES = {
    "reboot": "restart",
    "restart_device": "restart",
    "shutdown_device": "shutdown",
    "kill_process": "stop_process",
    "terminate_process": "stop_process",
    "run_command": "execute_shell",
    "shell": "execute_shell",
}


def _payload_from_document(document: dict) -> dict:
    """Build the payload sent to the agent from a command document.

    `note` travels with it: the agent logs it, so the operator's reason for
    the command appears in the device's own activity log rather than only in
    the platform that issued it.
    """
    command_type = str(document.get("type", "")).strip().lower()
    payload: dict = {"command": _TYPE_ALIASES.get(command_type, command_type)}

    for key, value in document.items():
        if key not in _ENVELOPE_KEYS:
            payload[key] = value

    payload["device_id"] = document.get("deviceId")
    payload["command_ref"] = {
        "id": str(document.get("id") or document.get("_id")),
        "type": document.get("type"),
        "requestedBy": document.get("requestedBy"),
        "createdAt": _iso(document.get("createdAt")),
        "note": document.get("note"),
    }
    return payload


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


watcher = CommandWatcher()
