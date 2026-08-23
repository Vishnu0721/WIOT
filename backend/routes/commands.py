"""Command dispatch.

Two ways in, one way out.

* `POST /api/commands/{device_id}` sends a command now and waits for the
  agent's answer. Useful when the caller wants a synchronous result.
* `POST /api/commands` queues a document into wiot.portal_commands. The
  watcher picks it up and delivers it whenever the device is reachable —
  which is what the Unified Web Platform uses, and what lets a command
  survive a device being offline at the moment it was issued.

Delivery itself prefers the device's persistent WebSocket channel and falls
back to its local webhook. The channel works from anywhere; the webhook only
works when the backend can route to the device, which is generally only true
on the same network.
"""

import asyncio

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from backend import command_watcher, database, ws_manager
from backend.auth import require_admin
from backend.models import CommandIn, QueuedCommandIn
from backend.services import telemetry_service

router = APIRouter(prefix="/api/commands", tags=["commands"])

FORWARD_TIMEOUT = 20.0


@router.post("")
async def queue_command(
    command: QueuedCommandIn,
    _admin: str = Depends(require_admin),
):
    """Queue a command for a device.

    Returns as soon as the document is stored. Delivery is the watcher's
    job, so a device that is asleep, rebooting or on a train simply receives
    the command when it comes back — the request does not fail because the
    device happens to be offline right now.
    """
    document = command.model_dump()
    document.setdefault("id", telemetry_service.new_command_id())
    document["status"] = command_watcher.STATUS_PENDING
    document["createdAt"] = telemetry_service.utcnow()

    try:
        await database.portal_commands().insert_one(dict(document))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    # Dispatch without waiting out a poll interval. The watcher would find
    # it anyway; this just removes the latency for commands issued here.
    command_watcher.watcher.notify()

    return {
        "status": "success",
        "message": "Command queued",
        "id": document["id"],
        "deviceId": document["deviceId"],
        "command_status": command_watcher.STATUS_PENDING,
        "device_connected": ws_manager.manager.is_connected(document["deviceId"]),
    }


@router.get("/{device_id}/queue")
async def list_queued(device_id: str, _admin: str = Depends(require_admin)):
    """The command queue for one device, newest first."""
    try:
        cursor = database.portal_commands().find(
            {"deviceId": device_id}, {"_id": 0}
        ).sort("createdAt", -1).limit(50)
        items = [_serialise(doc) async for doc in cursor]
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e
    return {"status": "success", "count": len(items), "commands": items}


@router.post("/{device_id}")
async def send_command(
    device_id: str,
    command: CommandIn,
    _admin: str = Depends(require_admin),
):
    """Send a command to one device and wait for its result.

    Admin-authenticated: commands are issued by the platform, not by devices,
    so a device's own token must not be able to drive other machines.
    """
    try:
        device = await telemetry_service.get_device(device_id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown device '{device_id}'",
        )

    # Stamp the target ID so the agent can verify the command is for it.
    payload = command.model_dump()
    payload["device_id"] = device_id

    connection = ws_manager.manager.get(device_id)
    if connection is not None:
        return await _send_over_channel(device_id, connection, payload)
    return await _send_over_webhook(device_id, device, payload)


async def _send_over_channel(device_id: str, connection, payload: dict) -> dict:
    """Preferred path: down the connection the agent already holds open."""
    command_id = telemetry_service.new_command_id()
    try:
        result = await connection.send_command(command_id, payload)
    except asyncio.TimeoutError as e:
        await telemetry_service.record_command(device_id, payload, False, "agent timed out")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=f"Agent '{device_id}' did not report a result in time",
        ) from e
    except Exception as e:  # noqa: BLE001 - connection died mid-command
        await telemetry_service.record_command(device_id, payload, False, str(e))
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Command channel to '{device_id}' failed: {e}",
        ) from e

    delivered = bool(result.get("success"))
    await telemetry_service.record_command(device_id, payload, delivered,
                                           str(result.get("message", ""))[:1000])
    return {
        "status": "success" if delivered else "error",
        "device_id": device_id,
        "transport": "channel",
        "agent_response": {
            "success": delivered,
            "message": result.get("message", ""),
            "device_id": result.get("device_id", device_id),
        },
    }


async def _send_over_webhook(device_id: str, device: dict, payload: dict) -> dict:
    """Fallback: the agent's own local listener.

    Only reachable when the backend can route to the device — same LAN, a
    VPN, or an explicitly forwarded port. Kept because it is the direct path
    when it does work, and because it is what an on-premises deployment with
    both tiers inside the network already relies on.
    """
    webhook_url = (device.get("webhook_url") or "").rstrip("/")
    if not webhook_url:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(f"Device '{device_id}' is not connected to the command channel "
                    f"and has no webhook URL registered"),
        )

    target = f"{webhook_url}/command"
    try:
        async with httpx.AsyncClient(timeout=FORWARD_TIMEOUT) as client:
            response = await client.post(target, json=payload)
    except httpx.HTTPError as e:
        await telemetry_service.record_command(device_id, payload, False, str(e))
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not reach agent at {target}: {e}",
        ) from e

    try:
        body = response.json()
    except ValueError:
        body = {"raw": response.text[:500]}

    delivered = response.status_code < 400
    await telemetry_service.record_command(device_id, payload, delivered, str(body)[:1000])

    if not delivered:
        # Surface the agent's own rejection (e.g. guardrails 403) verbatim.
        raise HTTPException(status_code=response.status_code, detail=body)

    return {"status": "success", "device_id": device_id,
            "transport": "webhook", "agent_response": body}


def _serialise(document: dict) -> dict:
    """Make a command document JSON-safe without renaming any of its fields."""
    out = {}
    for key, value in document.items():
        out[key] = value.isoformat() if hasattr(value, "isoformat") else value
    result = out.get("result")
    if isinstance(result, dict):
        out["result"] = {
            k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in result.items()
        }
    return out
