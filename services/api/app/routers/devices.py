from fastapi import APIRouter, Depends, Query

from app.deps import AuthenticatedUser, get_current_user, get_uow
from app.repositories.interfaces import UnitOfWork
from app.schemas import (
    DeviceOut,
    MetricSampleOut,
    RunningAppOut,
    SuccessEnvelope,
)
from app.services.device_service import DeviceService

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("", response_model=SuccessEnvelope[list[DeviceOut]])
def list_devices(
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[list[DeviceOut]]:
    return SuccessEnvelope(data=DeviceService(uow).list_devices())


@router.get("/{device_id}", response_model=SuccessEnvelope[DeviceOut])
def get_device(
    device_id: str,
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[DeviceOut]:
    return SuccessEnvelope(data=DeviceService(uow).get_device(device_id))


@router.get(
    "/{device_id}/metrics",
    response_model=SuccessEnvelope[list[MetricSampleOut]],
)
def get_metrics(
    device_id: str,
    hours: int = Query(default=6, ge=1, le=168),
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[list[MetricSampleOut]]:
    return SuccessEnvelope(
        data=DeviceService(uow).get_metric_history(device_id, hours=hours)
    )


@router.get(
    "/{device_id}/apps",
    response_model=SuccessEnvelope[list[RunningAppOut]],
)
def get_apps(
    device_id: str,
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[list[RunningAppOut]]:
    return SuccessEnvelope(data=DeviceService(uow).get_running_apps(device_id))
