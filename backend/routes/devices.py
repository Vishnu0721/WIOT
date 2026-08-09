"""Device registry endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status

from backend.auth import require_device_token
from backend.models import DeviceRegistration
from backend.services import telemetry_service

router = APIRouter(prefix="/api/devices", tags=["devices"])


@router.post("/register")
async def register_device(
    registration: DeviceRegistration,
    _token: str = Depends(require_device_token),
):
    """Register or re-register a device. Idempotent on device_id."""
    try:
        device = await telemetry_service.register_device(registration)
    except Exception as e:  # noqa: BLE001 - DB failures become 503, not 500
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    return {
        "status": "success",
        "message": "Device registered",
        "device": {
            "device_id": device.get("device_id"),
            "hostname": device.get("hostname"),
            "platform": device.get("platform"),
            "agent_version": device.get("agent_version"),
            "status": device.get("status"),
        },
    }


@router.get("")
async def list_devices(_token: str = Depends(require_device_token)):
    try:
        devices = await telemetry_service.list_devices()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    for device in devices:
        for field in ("registered_at", "last_seen"):
            if hasattr(device.get(field), "isoformat"):
                device[field] = device[field].isoformat()

    return {"status": "success", "count": len(devices), "devices": devices}
