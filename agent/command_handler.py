"""The single path every remote command takes before touching the OS.

Both transports — the local webhook (HTTP) and the persistent command
channel (WebSocket) — call `handle_command()`. There is deliberately only
one implementation: a second execution path would be a second place for
guardrails to be forgotten.

    payload ─▶ device targeting ─▶ guardrails.validate() ─▶ execute ─▶ log
"""

import asyncio
from dataclasses import dataclass, field

import guardrails
from device_identity import get_device_id
from logger import get_logger

logger = get_logger()


@dataclass
class CommandOutcome:
    """Result of one command, in a transport-neutral shape."""

    success: bool
    message: str
    status_code: int = 200
    device_id: str = ""
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        body = {"success": self.success, "message": self.message, "device_id": self.device_id}
        body.update(self.extra)
        return body


async def handle_command(payload, on_event=None) -> CommandOutcome:
    """Validate and run one command.

    `on_event(kind, label)` lets a caller surface "command received" in the
    UI without this module knowing anything about the UI.
    """
    our_id = get_device_id()

    if not isinstance(payload, dict):
        logger.log("WARNING", "Command rejected", "Payload must be a JSON object")
        return CommandOutcome(False, "payload must be an object", 400, our_id)

    # Device targeting: refuse anything addressed to another device.
    target_id = payload.get("device_id")
    if target_id is not None and target_id != our_id:
        logger.log("WARNING", "Command rejected", f"Addressed to another device: {target_id}")
        return CommandOutcome(
            False, "device_id mismatch", 409, our_id, {"this_device": our_id}
        )

    command_name = payload.get("command", "unknown")
    label = guardrails.command_label(command_name)
    logger.log("INFO", f"Command received: {label}")
    if on_event:
        on_event("command_received", label)

    result = guardrails.validate(payload)
    if not result.allowed:
        logger.log("WARNING", f"Command rejected: {label}", result.reason)
        return CommandOutcome(False, result.reason, 403, our_id)

    # Execution is blocking work; keep it off the event loop.
    from webhook import execute_normalized

    success, message = await asyncio.to_thread(execute_normalized, result.normalized)
    if success:
        logger.log("INFO", f"Command executed: {label}", message)
    else:
        logger.log("ERROR", f"Command failed: {label}", message)
    return CommandOutcome(success, message, 200, our_id)


# --- translation from the platform's command document -------------------

# The document in wiot.device_commands uses `type` for the action and may
# carry action-specific fields alongside it. Anything not listed here is
# passed straight through to guardrails, which rejects what it does not
# recognise — no command bypasses the allowlist by way of this mapping.
_TYPE_ALIASES = {
    "reboot": "restart",
    "restart_device": "restart",
    "shutdown_device": "shutdown",
    "kill_process": "stop_process",
    "terminate_process": "stop_process",
    "run_command": "execute_shell",
    "shell": "execute_shell",
}

# Document keys that describe the request itself rather than the action.
_ENVELOPE_KEYS = {"id", "_id", "deviceId", "device_id", "type", "status",
                  "requestedBy", "createdAt", "updatedAt", "note", "result",
                  "dispatchedAt", "completedAt"}


def payload_from_document(document: dict) -> dict:
    """Turn a device_commands document into a command payload.

    Envelope fields (id, requestedBy, createdAt, note, ...) are dropped from
    the action payload but preserved by the caller — they belong to the
    request record, not to the thing being executed.
    """
    command_type = str(document.get("type", "")).strip().lower()
    payload = {"command": _TYPE_ALIASES.get(command_type, command_type)}

    for key, value in document.items():
        if key not in _ENVELOPE_KEYS:
            payload[key] = value

    payload["device_id"] = document.get("deviceId") or document.get("device_id")
    return payload
