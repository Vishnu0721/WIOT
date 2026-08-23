"""Registry of live agent connections, and the request/response plumbing
that lets a command be pushed down one of them and awaited.

An agent dials in (see routes/agent_ws.py) and stays connected. This module
is what turns "device WIOT-abc is connected" into "I can run a command on
WIOT-abc and get its answer back", which is the piece the command watcher
needs and the only piece it needs.

Process-local by design: it maps a device to a socket held by *this* process,
and a socket cannot be shared between processes. Running several backend
workers therefore needs a shared dispatch bus (see the note in
command_watcher.py) — the registry itself would not be the thing to change.
"""

import asyncio
from datetime import datetime, timezone

from fastapi import WebSocket

# How long to wait for an agent to report a command's result. Generous
# because some commands legitimately take a while (a service restart, a
# shell command with a 15s timeout of its own), bounded because a command
# must never be able to pin a slot forever.
RESULT_TIMEOUT = 120.0


class AgentConnection:
    """One connected agent."""

    def __init__(self, device_id: str, socket: WebSocket):
        self.device_id = device_id
        self.socket = socket
        self.connected_at = datetime.now(timezone.utc)
        self.commands_sent = 0
        # Serialises sends: two commands dispatched concurrently to the same
        # device must not interleave frames on one socket.
        self._send_lock = asyncio.Lock()
        # command_id -> Future awaiting that command's result frame.
        self._pending: dict[str, asyncio.Future] = {}

    async def send_command(self, command_id: str, payload: dict) -> dict:
        """Push one command and wait for the agent's result.

        Raises asyncio.TimeoutError if the agent never answers, and whatever
        the socket raises if the connection dies mid-flight. Both are the
        caller's cue to leave the command for a later attempt.
        """
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        self._pending[command_id] = future
        try:
            async with self._send_lock:
                await self.socket.send_json({
                    "type": "command",
                    "command_id": command_id,
                    "payload": payload,
                })
            self.commands_sent += 1
            return await asyncio.wait_for(future, timeout=RESULT_TIMEOUT)
        finally:
            self._pending.pop(command_id, None)

    def resolve(self, command_id: str, result: dict) -> bool:
        """Hand a result frame to whoever is waiting for it."""
        future = self._pending.get(command_id)
        if future is None or future.done():
            return False
        future.set_result(result)
        return True

    def fail_all(self, error: Exception) -> None:
        """Wake every waiter when the connection goes away, rather than
        leaving them to time out one by one."""
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(error)
        self._pending.clear()

    def describe(self) -> dict:
        return {
            "device_id": self.device_id,
            "connected_at": self.connected_at.isoformat(),
            "commands_sent": self.commands_sent,
            "awaiting_results": len(self._pending),
        }


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str, AgentConnection] = {}
        self._lock = asyncio.Lock()

    async def register(self, device_id: str, socket: WebSocket) -> AgentConnection:
        """Adopt a new connection for a device.

        If that device already had one — a laptop that slept and redialled
        before the old socket timed out — the stale one is displaced, so a
        device is never represented by two sockets and commands cannot be
        sent down a connection nobody is listening to.
        """
        connection = AgentConnection(device_id, socket)
        async with self._lock:
            previous = self._connections.get(device_id)
            self._connections[device_id] = connection
        if previous is not None:
            previous.fail_all(ConnectionResetError("replaced by a newer connection"))
            try:
                await previous.socket.close(code=1012)  # service restart
            except Exception:  # noqa: BLE001 - it is already gone; that is the point
                pass
        return connection

    async def unregister(self, connection: AgentConnection) -> None:
        async with self._lock:
            # Only remove it if it is still the current one: a reconnect may
            # already have replaced it, and dropping the new socket because
            # the old one finished closing would be a self-inflicted outage.
            if self._connections.get(connection.device_id) is connection:
                self._connections.pop(connection.device_id, None)
        connection.fail_all(ConnectionResetError("agent disconnected"))

    def get(self, device_id: str) -> AgentConnection | None:
        return self._connections.get(device_id)

    def is_connected(self, device_id: str) -> bool:
        return device_id in self._connections

    def connected_devices(self) -> list[str]:
        return sorted(self._connections)

    def describe_all(self) -> list[dict]:
        return [c.describe() for c in self._connections.values()]


# One registry per backend process.
manager = ConnectionManager()
