"""Device enrollment and registry endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.auth import require_admin, require_device
from backend.models import DeviceRegistration, EnrollmentRequest
from backend.rate_limit import device_limiter, ip_limiter
from backend.services import telemetry_service

router = APIRouter(prefix="/api/devices", tags=["devices"])


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/enroll")
async def enroll_device(request: EnrollmentRequest, http_request: Request):
    """Self-service enrollment — no operator step, no shared secret.

    Deliberately not protected by a device token: this is how a device gets
    its first one. A caller only ever receives a token for a device ID it
    supplied, so this grants no access to anyone else's data; the value being
    protected is the integrity of the registry, which is why the endpoint is
    rate limited and locked devices cannot re-enroll.

    The plaintext token is returned here and nowhere else; only its hash is
    persisted, and it is never logged.
    """
    for limiter, key, what in (
        (device_limiter, request.device_id, "this device"),
        (ip_limiter, _client_key(http_request), "this network"),
    ):
        allowed, retry_after = limiter.allow(key)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many enrollment attempts from {what}; try again later",
                headers={"Retry-After": str(retry_after)},
            )

    registration = DeviceRegistration(
        device_id=request.device_id,
        hostname=request.hostname,
        platform=request.platform,
        agent_version=request.agent_version,
        webhook_url=request.webhook_url,
    )
    try:
        device, token, is_new = await telemetry_service.enroll_device(registration)
    except telemetry_service.EnrollmentBlocked as e:
        # An administrator locked this device. Re-enrolling must not be a way
        # around that, so refuse rather than issuing a fresh token.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e)) from e
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    return {
        "status": "success",
        "message": "Device enrolled" if is_new else "Device re-enrolled; token rotated",
        "device_id": device.get("device_id"),
        "new_device": is_new,
        # Returned exactly once — the agent stores it via the OS keystore.
        "device_token": token,
    }


@router.post("/register")
async def register_device(
    registration: DeviceRegistration,
    device: dict = Depends(require_device),
):
    """Refresh an enrolled device's metadata (hostname, webhook URL, ...).

    Authenticated with the device's own token; a device may only update its
    own record.
    """
    if registration.device_id != device.get("device_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token does not belong to this device_id",
        )
    try:
        updated = await telemetry_service.register_device(registration)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    return {
        "status": "success",
        "message": "Device registered",
        "device": {
            "device_id": updated.get("device_id"),
            "hostname": updated.get("hostname"),
            "platform": updated.get("platform"),
            "agent_version": updated.get("agent_version"),
            "status": updated.get("status"),
        },
    }


@router.get("")
async def list_devices(_admin: str = Depends(require_admin)):
    try:
        devices = await telemetry_service.list_devices()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    for entry in devices:
        for field in ("registered_at", "last_seen", "token_issued_at"):
            if hasattr(entry.get(field), "isoformat"):
                entry[field] = entry[field].isoformat()
    return {"status": "success", "count": len(devices), "devices": devices}


async def _set_state(device_id: str, state: str, verb: str) -> dict:
    try:
        found = await telemetry_service.set_device_token_status(device_id, state)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e
    if not found:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown device")
    return {"status": "success", "message": f"{device_id} {verb}", "token_status": state}


@router.post("/{device_id}/revoke")
async def revoke_device(device_id: str, _admin: str = Depends(require_admin)):
    """Revoke a device. Its next request gets 403 and it cannot enroll its
    way back in; other devices are unaffected."""
    return await _set_state(device_id, telemetry_service.STATE_REVOKED, "revoked")


@router.post("/{device_id}/disable")
async def disable_device(device_id: str, _admin: str = Depends(require_admin)):
    """Disable a device — same enforcement as revoke, different intent:
    a temporary hold rather than a permanent withdrawal."""
    return await _set_state(device_id, telemetry_service.STATE_DISABLED, "disabled")


@router.post("/{device_id}/reactivate")
async def reactivate_device(device_id: str, _admin: str = Depends(require_admin)):
    """Return a revoked or disabled device to service. Its old token stays
    valid — reactivation restores the record, it does not rotate secrets."""
    return await _set_state(device_id, telemetry_service.STATE_ACTIVE, "reactivated")
