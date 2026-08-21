"""Device enrollment and registry endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status

from backend.auth import require_admin, require_device
from backend.models import (
    DeviceRegistration,
    EnrollmentCodeRequest,
    EnrollmentRequest,
)
from backend.services import telemetry_service

router = APIRouter(prefix="/api/devices", tags=["devices"])


@router.post("/enroll")
async def enroll_device(request: EnrollmentRequest):
    """Self-service enrollment, gated by a one-time enrollment code.

    Deliberately not protected by a device token — this is how a device gets
    its first one. It is *not* an open endpoint: without a valid, unexpired,
    unused enrollment code no token is issued, so discovering the URL does
    not let anyone register unlimited devices.

    The plaintext token is returned here and nowhere else; only its hash is
    persisted, and it is never logged.
    """
    ok, reason = await _consume_code(request.enrollment_code)
    if not ok:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    registration = DeviceRegistration(
        device_id=request.device_id,
        hostname=request.hostname,
        platform=request.platform,
        agent_version=request.agent_version,
        webhook_url=request.webhook_url,
    )
    try:
        device, token = await telemetry_service.enroll_device(registration)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    return {
        "status": "success",
        "message": "Device enrolled",
        "device_id": device.get("device_id"),
        # Returned exactly once — the agent stores it via the OS keystore.
        "device_token": token,
    }


async def _consume_code(code: str) -> tuple[bool, str]:
    try:
        return await telemetry_service.consume_enrollment_code(code)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e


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


@router.post("/{device_id}/revoke")
async def revoke_device(device_id: str, _admin: str = Depends(require_admin)):
    """Revoke a device's token. Its next request gets 403; others are
    unaffected."""
    found = await telemetry_service.set_device_token_status(device_id, "revoked")
    if not found:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown device")
    return {"status": "success", "message": f"{device_id} revoked"}


@router.post("/{device_id}/reactivate")
async def reactivate_device(device_id: str, _admin: str = Depends(require_admin)):
    found = await telemetry_service.set_device_token_status(device_id, "active")
    if not found:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown device")
    return {"status": "success", "message": f"{device_id} reactivated"}


# ------------------------------------------------ enrollment codes ------

codes_router = APIRouter(prefix="/api/enrollment-codes", tags=["enrollment"])


@codes_router.post("")
async def create_code(request: EnrollmentCodeRequest, _admin: str = Depends(require_admin)):
    """Mint an enrollment code. The plaintext is shown only in this response."""
    try:
        created = await telemetry_service.create_enrollment_code(
            max_uses=request.max_uses, ttl_hours=request.ttl_hours, note=request.note
        )
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e
    return {"status": "success", **created}


@codes_router.get("")
async def list_codes(_admin: str = Depends(require_admin)):
    return {"status": "success", "codes": await telemetry_service.list_enrollment_codes()}


@codes_router.post("/revoke")
async def revoke_code(request: EnrollmentCodeRequest, _admin: str = Depends(require_admin)):
    if not request.code:
        raise HTTPException(status_code=400, detail="'code' is required")
    revoked = await telemetry_service.revoke_enrollment_code(request.code)
    if not revoked:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown code")
    return {"status": "success", "message": "Enrollment code revoked"}
