"""Command dispatch.

The Unified Web Platform posts a command here addressed to one device ID.
The backend looks that device up in the registry and forwards the command to
that device's own webhook listener, stamping the target device_id into the
payload so the agent can refuse anything not addressed to it.
"""

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from backend.auth import require_admin
from backend.models import CommandIn
from backend.services import telemetry_service

router = APIRouter(prefix="/api/commands", tags=["commands"])

FORWARD_TIMEOUT = 20.0


@router.post("/{device_id}")
async def send_command(
    device_id: str,
    command: CommandIn,
    _admin: str = Depends(require_admin),
):
    """Dispatch a command to one device.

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

    webhook_url = (device.get("webhook_url") or "").rstrip("/")
    if not webhook_url:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Device '{device_id}' has no webhook URL registered",
        )

    # Stamp the target ID so the agent can verify the command is for it.
    payload = command.model_dump()
    payload["device_id"] = device_id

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

    return {"status": "success", "device_id": device_id, "agent_response": body}
