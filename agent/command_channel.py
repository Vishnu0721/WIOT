"""Persistent outbound command channel: Agent ─▶ FastAPI (WebSocket).

Why outbound: a device is almost never reachable from the backend. It sits
behind NAT or a corporate firewall, its LAN address is meaningless outside
its own network, and asking a user to forward a port is not an option. So the
agent dials out and keeps that one connection open; the backend pushes
commands down it. Nothing needs to be reachable except the backend itself.

The channel is a transport and nothing more. A command that arrives here goes
through exactly the same `command_handler.handle_command()` as one that
arrives on the local webhook — same targeting check, same guardrails, same
executor. There is no second execution path.

Lifetime: its own thread with its own event loop, like the webhook listener,
so neither the Qt GUI thread nor the telemetry collector is ever blocked by
network waits. Reconnection is automatic with exponential backoff; while the
channel is down the backend simply leaves commands pending, and they are
delivered when it comes back.
"""

import asyncio
import json
import random
import threading
from urllib.parse import urlparse, urlunparse

import websockets

import command_handler
import config
from device_identity import get_device_id
from logger import get_logger

logger = get_logger()

# Backoff schedule for reconnection. Starts responsive so a backend restart
# is picked up within seconds, and tops out low enough that an agent left
# running over a long outage still reconnects promptly, without the fleet
# turning into a thundering herd (see the jitter below).
INITIAL_BACKOFF = 2.0
MAX_BACKOFF = 60.0
BACKOFF_FACTOR = 2.0

# Keepalive. NAT tables and corporate proxies drop idle connections silently;
# without pings the agent would believe it is connected long after it stopped
# receiving anything.
PING_INTERVAL = 20.0
PING_TIMEOUT = 20.0

OPEN_TIMEOUT = 15.0
CLOSE_TIMEOUT = 5.0

# Guard against a malformed or hostile frame: a command document is small.
MAX_MESSAGE_BYTES = 256 * 1024


def websocket_url(server_url: str) -> str:
    """Derive the channel URL from the configured backend URL.

    http -> ws and https -> wss, so a TLS-protected backend gets a
    TLS-protected channel without a second setting to keep in sync.
    """
    parsed = urlparse((server_url or "").strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"server_url must be http or https, got '{parsed.scheme or 'nothing'}'")
    if not parsed.netloc:
        raise ValueError("server_url must include a host")

    scheme = "wss" if parsed.scheme == "https" else "ws"
    path = parsed.path.rstrip("/") + "/api/agent/ws"
    return urlunparse((scheme, parsed.netloc, path, "", "", ""))


class CommandChannel:
    """Keeps one WebSocket to the backend open for as long as the agent runs."""

    def __init__(self, on_event=None, on_state=None):
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop = threading.Event()
        self._connected = threading.Event()

        self.server_url = ""
        self.last_error = ""
        self.connect_attempts = 0
        self.commands_handled = 0

        self.on_event = on_event   # callback(event_type, command_label)
        self.on_state = on_state   # callback(connected: bool, detail: str)

    # -- lifecycle --

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @property
    def is_connected(self) -> bool:
        return self._connected.is_set()

    def start(self, server_url: str) -> None:
        if self.is_running:
            self.stop()
        self.server_url = server_url
        self.last_error = ""
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="wiot-command-channel", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Idempotent. Safe to call when the channel never started."""
        self._stop.set()
        loop = self._loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(lambda: None)  # wake the loop
            except RuntimeError:
                pass
        if self._thread:
            self._thread.join(timeout=8)
        self._thread = None
        self._connected.clear()

    # -- internals --

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._supervise())
        except BaseException as e:  # noqa: BLE001
            # This thread has no console in a packaged build; an error that
            # escaped here would make the channel look like it simply never
            # connected. Record it instead.
            self.last_error = f"{type(e).__name__}: {e}"
            logger.log("ERROR", "Command channel crashed", self.last_error)
        finally:
            self._connected.clear()
            self._loop.close()

    async def _supervise(self) -> None:
        """Reconnect forever until stopped, backing off between attempts."""
        backoff = INITIAL_BACKOFF
        while not self._stop.is_set():
            try:
                await self._session()
                # A clean close is normal (backend restart, deploy) — try
                # again promptly rather than treating it as a failure.
                backoff = INITIAL_BACKOFF
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - any failure means "retry later"
                self.last_error = f"{type(e).__name__}: {e}"
                logger.log_throttled(
                    "WARNING",
                    "Command channel disconnected",
                    f"{self.last_error}; retrying every {backoff:.0f}s",
                    interval=300.0,
                )
            finally:
                if self._connected.is_set():
                    self._connected.clear()
                    self._notify_state(False, self.last_error or "disconnected")

            if self._stop.is_set():
                break
            # Jitter keeps a restarted backend from being hit by every agent
            # in the fleet at the same instant.
            await self._sleep_interruptible(backoff * (0.8 + 0.4 * random.random()))
            backoff = min(backoff * BACKOFF_FACTOR, MAX_BACKOFF)

    async def _sleep_interruptible(self, seconds: float) -> None:
        """Sleep, but notice a stop request within a second of it happening."""
        remaining = seconds
        while remaining > 0 and not self._stop.is_set():
            await asyncio.sleep(min(1.0, remaining))
            remaining -= 1.0

    async def _session(self) -> None:
        """One connection, from handshake to close."""
        url = websocket_url(self.server_url)
        token = config.get_device_token()
        if not token:
            # Nothing to authenticate with yet. Enrollment happens first;
            # this is a normal state during first-run startup, not an error.
            raise RuntimeError("no device token yet")

        device_id = get_device_id()
        self.connect_attempts += 1

        async with websockets.connect(
            url,
            additional_headers={
                "Authorization": f"Bearer {token}",
                "X-Device-Id": device_id,
            },
            ping_interval=PING_INTERVAL,
            ping_timeout=PING_TIMEOUT,
            open_timeout=OPEN_TIMEOUT,
            close_timeout=CLOSE_TIMEOUT,
            max_size=MAX_MESSAGE_BYTES,
        ) as socket:
            self._connected.set()
            self.last_error = ""
            logger.reset_throttle("Command channel disconnected")
            logger.log("INFO", "Command channel connected", url)
            self._notify_state(True, url)

            await socket.send(json.dumps({
                "type": "hello",
                "device_id": device_id,
                "agent_version": getattr(config, "AGENT_VERSION", ""),
            }))

            while not self._stop.is_set():
                try:
                    raw = await asyncio.wait_for(socket.recv(), timeout=1.0)
                except asyncio.TimeoutError:
                    # No traffic for a second — normal. Loop so a stop
                    # request is noticed promptly instead of blocking on recv.
                    continue
                await self._on_message(socket, raw)

            await socket.close()

    async def _on_message(self, socket, raw) -> None:
        try:
            message = json.loads(raw)
        except (TypeError, ValueError):
            logger.log("WARNING", "Command channel", "Ignored a frame that was not valid JSON")
            return
        if not isinstance(message, dict):
            logger.log("WARNING", "Command channel", "Ignored a frame that was not an object")
            return

        kind = message.get("type")
        if kind == "ping":
            await socket.send(json.dumps({"type": "pong"}))
            return
        if kind != "command":
            return

        command_id = message.get("command_id")
        payload = message.get("payload")

        outcome = await command_handler.handle_command(payload, self.on_event)
        self.commands_handled += 1

        # The result goes back down the same socket. The backend needs it to
        # move the command out of "dispatching", so a failure to reply would
        # leave the record stuck — send it even when the command failed.
        await socket.send(json.dumps({
            "type": "result",
            "command_id": command_id,
            "device_id": outcome.device_id,
            "success": outcome.success,
            "message": outcome.message,
        }))

    def _notify_state(self, connected: bool, detail: str) -> None:
        if self.on_state:
            try:
                self.on_state(connected, detail)
            except Exception:  # noqa: BLE001 - a broken observer must not kill the channel
                logger.log("ERROR", "Command channel observer failed")

    def stats(self) -> dict:
        return {
            "running": self.is_running,
            "connected": self.is_connected,
            "attempts": self.connect_attempts,
            "commands_handled": self.commands_handled,
            "last_error": self.last_error,
        }
