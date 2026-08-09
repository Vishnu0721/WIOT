"""Telemetry ingest and query endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.auth import require_device_token
from backend.models import TelemetryIn
from backend.services import telemetry_service

router = APIRouter(prefix="/api/telemetry", tags=["telemetry"])


@router.post("")
async def ingest_telemetry(
    payload: TelemetryIn,
    _token: str = Depends(require_device_token),
):
    """Authenticate the device, validate the payload, store it, and refresh
    the device's last_seen timestamp."""
    try:
        await telemetry_service.store_telemetry(payload)
    except Exception as e:  # noqa: BLE001 - DB failures become 503, not 500
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    return {"status": "success", "message": "Telemetry received"}


@router.get("/{device_id}")
async def read_telemetry(
    device_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    _token: str = Depends(require_device_token),
):
    try:
        documents = await telemetry_service.get_telemetry(device_id, limit)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    return {
        "status": "success",
        "device_id": device_id,
        "count": len(documents),
        "telemetry": documents,
    }
