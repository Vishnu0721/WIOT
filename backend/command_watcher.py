"""Recovery for commands that were claimed but never resolved.

With polling, nothing here dispatches anything — an agent claims its own work
via `GET /api/agent/commands/poll` and reports back via the result endpoint.
What still needs a background task is the one case the request/response cycle
cannot cover on its own: an agent claims a command, moving it to
`dispatched`, and then dies before reporting. Nothing will ever answer for
that command, and without intervention it sits in `dispatched` forever,
looking to an operator exactly like a command that is still running.

So this sweeps such commands back to `pending` after COMMAND_CLAIM_TIMEOUT,
where the next poll picks them up.

The timeout is the whole design tension. Too short and a slow-but-healthy
command gets handed out a second time while the first is still running; too
long and a crashed agent's work stalls. It is generous by default (three
minutes, against a 15s command ceiling in the agent) and configurable,
because the right value depends on how long that fleet's commands take.

Re-delivery is therefore at-least-once, not exactly-once. Every allowlisted
command is safe to repeat; `attempts` on the document records how many times
one has been handed out, so a command that keeps coming back is visible
rather than silently looping.
"""

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from pymongo.errors import PyMongoError

from backend import database

logger = logging.getLogger("wiot.backend")

STATUS_PENDING = "pending"
STATUS_DISPATCHED = "dispatched"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"

# How long a command may sit in `dispatched` before it is assumed abandoned.
CLAIM_TIMEOUT = float(os.getenv("COMMAND_CLAIM_TIMEOUT", "180"))

# How often to look. No need to be brisk: this only ever catches a crash.
SWEEP_INTERVAL = float(os.getenv("COMMAND_SWEEP_INTERVAL", "30"))

# Give up after this many hand-outs. A command that has been claimed this
# often is not going to succeed, and re-delivering it forever would be a slow
# loop nobody notices.
MAX_ATTEMPTS = int(os.getenv("COMMAND_MAX_ATTEMPTS", "5"))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CommandRecovery:
    """One background task per backend process."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

        self.mode = "stopped"
        self.last_error = ""
        self.recovered = 0
        self.abandoned = 0

    @property
    def is_running(self) -> bool:
        return bool(self._task and not self._task.done())

    async def start(self) -> None:
        if self.is_running:
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="wiot-command-recovery")
        logger.info("Command recovery started on %s.%s (claim timeout %.0fs)",
                    database.DATABASE_NAME, database.PORTAL_COMMANDS_COLLECTION,
                    CLAIM_TIMEOUT)

    async def stop(self) -> None:
        """Cancel and wait, so an interrupted deploy never leaves a task
        writing to a database connection that is about to close."""
        self._stop.set()
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception as e:  # noqa: BLE001 - shutdown must not raise
            logger.warning("Command recovery stopped with an error: %s", e)
        self.mode = "stopped"
        logger.info("Command recovery stopped")

    async def _run(self) -> None:
        self.mode = "sweeping"
        # A restarted backend inherits whatever the previous one left behind,
        # so sweep immediately rather than waiting out the first interval.
        while not self._stop.is_set():
            try:
                await self._sweep()
                self.last_error = ""
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - must outlive a DB blip
                self.last_error = f"{type(e).__name__}: {e}"
                logger.warning("Command recovery sweep failed (%s); continuing",
                               self.last_error)
            await self._sleep(SWEEP_INTERVAL)

    async def _sleep(self, seconds: float) -> None:
        """Sleep unless stopped first — no busy loop, no shutdown lag."""
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    async def _sweep(self) -> None:
        cutoff = _utcnow() - timedelta(seconds=CLAIM_TIMEOUT)
        stale = {"status": STATUS_DISPATCHED, "dispatched_at": {"$lt": cutoff}}

        try:
            # Anything already handed out too many times is failed outright
            # rather than returned to the queue.
            exhausted = await database.portal_commands().update_many(
                {**stale, "attempts": {"$gte": MAX_ATTEMPTS}},
                {"$set": {"status": STATUS_FAILED,
                          "failed_at": _utcnow(),
                          "ack": {
                              "success": False,
                              "message": (f"Abandoned after {MAX_ATTEMPTS} delivery "
                                          f"attempts with no result reported"),
                              "received_at": _utcnow()}}},
            )
            returned = await database.portal_commands().update_many(
                {**stale, "attempts": {"$lt": MAX_ATTEMPTS}},
                {"$set": {"status": STATUS_PENDING}, "$unset": {"dispatched_at": ""}},
            )
        except PyMongoError as e:
            raise RuntimeError(f"MongoDB unavailable: {e}") from e

        if returned.modified_count:
            self.recovered += returned.modified_count
            logger.info("Returned %d stalled command(s) to pending",
                        returned.modified_count)
        if exhausted.modified_count:
            self.abandoned += exhausted.modified_count
            logger.warning("Failed %d command(s) that were never answered",
                           exhausted.modified_count)

    def stats(self) -> dict:
        return {
            "running": self.is_running,
            "mode": self.mode,
            "recovered": self.recovered,
            "abandoned": self.abandoned,
            "claim_timeout": CLAIM_TIMEOUT,
            "sweep_interval": SWEEP_INTERVAL,
            "last_error": self.last_error,
        }


watcher = CommandRecovery()
