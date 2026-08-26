"""Command polling worker: the agent asks the backend for work.

Why the agent asks rather than being told: a device sits behind NAT with no
address a hosted backend could dial, so `http://localhost:5000` on this PC is
meaningless to a server on Render — it resolves to that server. Polling is
the only arrangement that keeps working wherever the backend is deployed, and
it needs no inbound port, no firewall rule and no tunnel.

    every COMMAND_POLL_INTERVAL seconds:
        GET  /api/get-command                (Bearer <device token>)
        if a command came back:
            command_handler.handle_command() -> guardrails -> executor
            POST /api/command-ack

Runs on its own thread with its own event loop, so neither the Qt GUI thread
nor the telemetry collector is ever blocked by a network wait. It is a
transport and nothing else: a collected command goes through the same
handler, the same guardrails and the same executor as any other. There is no
second execution path.
"""

import asyncio
import os
import threading

import httpx

import command_handler
import config
from logger import get_logger

logger = get_logger()

# How often to ask. Three seconds is responsive enough that an operator does
# not notice, and cheap: one small authenticated GET that almost always
# answers {"command": null}.
POLL_INTERVAL = float(os.getenv("COMMAND_POLL_INTERVAL", "3"))

# Backoff when the backend is unreachable. Without it an offline laptop would
# hammer a dead endpoint every three seconds forever.
MAX_BACKOFF = 60.0
BACKOFF_FACTOR = 2.0

POLL_TIMEOUT = 20.0
ACK_TIMEOUT = 30.0

# An ack that cannot be delivered is retried this many times before being
# dropped. Dropping it is safe: the backend's recovery sweep returns an
# unacknowledged command to `pending`.
ACK_ATTEMPTS = 3


class CommandPoller:
    """Polls for commands for as long as the agent runs."""

    def __init__(self, on_event=None, on_state=None):
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop = threading.Event()
        self._reachable = threading.Event()

        self.server_url = ""
        self.last_error = ""
        self.polls = 0
        self.commands_handled = 0

        self.on_event = on_event   # callback(event_type, command_label)
        self.on_state = on_state   # callback(connected: bool, detail: str)

    # -- lifecycle --

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @property
    def is_connected(self) -> bool:
        """Whether the last poll actually reached the backend."""
        return self._reachable.is_set()

    def start(self, server_url: str) -> None:
        """Idempotent: a second call while running replaces the worker rather
        than adding one, so there can never be two polling loops."""
        if self.is_running:
            self.stop()
        self.server_url = server_url
        self.last_error = ""
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="wiot-command-poller",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Idempotent. Safe to call when the poller never started."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=POLL_TIMEOUT + 5)
        self._thread = None
        self._reachable.clear()

    # -- internals --

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._poll_forever())
        except BaseException as e:  # noqa: BLE001
            # This thread has no console in a packaged build; an error that
            # escaped here would make polling look like it simply stopped.
            self.last_error = f"{type(e).__name__}: {e}"
            logger.log("ERROR", "Command poller crashed", self.last_error)
        finally:
            self._reachable.clear()
            self._loop.close()

    async def _poll_forever(self) -> None:
        backoff = POLL_INTERVAL
        logger.log("INFO", "Command polling started",
                   f"{self._poll_url()} every {POLL_INTERVAL:.0f}s")

        async with httpx.AsyncClient(timeout=POLL_TIMEOUT) as client:
            while not self._stop.is_set():
                try:
                    document = await self._poll_once(client)
                    if not self._reachable.is_set():
                        self._reachable.set()
                        self.last_error = ""
                        logger.reset_throttle("Command polling failed")
                        logger.log("INFO", "Command polling connected", self._poll_url())
                        self._notify(True, self._poll_url())
                    backoff = POLL_INTERVAL

                    if document is not None:
                        await self._handle(client, document)
                        # Come straight back: a burst of queued commands
                        # should drain quickly rather than one per interval.
                        continue

                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001 - any failure means "retry later"
                    self.last_error = f"{type(e).__name__}: {e}"
                    if self._reachable.is_set():
                        self._reachable.clear()
                        self._notify(False, self.last_error)
                    logger.log_throttled(
                        "WARNING", "Command polling failed",
                        f"{self.last_error}; retrying every {backoff:.0f}s",
                        interval=300.0,
                    )
                    backoff = min(backoff * BACKOFF_FACTOR, MAX_BACKOFF)

                await self._sleep(backoff)

    async def _sleep(self, seconds: float) -> None:
        """Sleep, but notice a stop request within a second of it happening."""
        remaining = seconds
        while remaining > 0 and not self._stop.is_set():
            await asyncio.sleep(min(1.0, remaining))
            remaining -= 1.0

    def _base(self) -> str:
        return (self.server_url or "").rstrip("/")

    def _poll_url(self) -> str:
        return f"{self._base()}/api/get-command"

    def _headers(self) -> dict:
        token = config.get_device_token()
        if not token:
            # Enrollment has not finished yet. Normal during first-run
            # startup, so it is raised rather than logged as an error.
            raise RuntimeError("no device token yet")
        return {"Authorization": f"Bearer {token}"}

    async def _poll_once(self, client: httpx.AsyncClient) -> dict | None:
        response = await client.get(self._poll_url(), headers=self._headers())
        if response.status_code == 401:
            raise RuntimeError("device token rejected")
        if response.status_code == 403:
            raise RuntimeError(f"device not permitted: {_detail(response)}")
        response.raise_for_status()
        body = response.json() or {}
        # {"command": null} means nothing to do; anything else is a command.
        return None if body.get("command") is None else body

    async def _handle(self, client: httpx.AsyncClient, response: dict) -> None:
        """Run one collected command and acknowledge it."""
        command_id = str(response.get("command_id") or "")
        payload = command_handler.payload_from_response(response)

        outcome = await command_handler.handle_command(payload, self.on_event)
        self.commands_handled += 1

        if not command_id:
            logger.log("WARNING", "Command had no id", "It cannot be acknowledged")
            return

        # A rejected command is still a finished command: the operator needs
        # to see *why* it did not run, so a guardrail refusal is acknowledged
        # as a failure rather than left to time out in `dispatched`.
        await self._ack(client, command_id, outcome.success, outcome.message)

    async def _ack(self, client: httpx.AsyncClient, command_id: str,
                   success: bool, message: str) -> None:
        url = f"{self._base()}/api/command-ack"
        body = {
            "command_id": command_id,
            "status": "completed" if success else "failed",
            "ack": {"success": success, "message": message[:4000]},
        }

        for attempt in range(1, ACK_ATTEMPTS + 1):
            try:
                response = await client.post(url, json=body, headers=self._headers(),
                                             timeout=ACK_TIMEOUT)
                if response.status_code < 400:
                    return
                if response.status_code in (404, 409):
                    # The backend no longer considers this command ours to
                    # answer — usually because the recovery sweep already
                    # returned it to the queue. Retrying cannot help.
                    logger.log("WARNING", "Command ack not accepted",
                               f"{command_id}: {_detail(response)}")
                    return
                raise RuntimeError(f"HTTP {response.status_code}: {_detail(response)}")
            except Exception as e:  # noqa: BLE001
                if attempt == ACK_ATTEMPTS:
                    # Not lost: with no ack recorded, the backend's sweep
                    # returns this command to pending and it is handed out
                    # again rather than disappearing.
                    logger.log("ERROR", "Could not acknowledge command",
                               f"{command_id}: {type(e).__name__}: {e}")
                    return
                await self._sleep(2.0 * attempt)

    def _notify(self, connected: bool, detail: str) -> None:
        if self.on_state:
            try:
                self.on_state(connected, detail)
            except Exception:  # noqa: BLE001 - a broken observer must not stop polling
                logger.log("ERROR", "Command poller observer failed")

    def stats(self) -> dict:
        return {
            "running": self.is_running,
            "connected": self.is_connected,
            "polls": self.polls,
            "commands_handled": self.commands_handled,
            "last_error": self.last_error,
            "interval": POLL_INTERVAL,
        }


def _detail(response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(body, dict):
        return str(body.get("detail", body))[:200]
    return str(body)[:200]
