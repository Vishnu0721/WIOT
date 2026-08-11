from fastapi import APIRouter, Depends, Query

from app.deps import AuthenticatedUser, get_current_user, get_uow, require_roles
from app.repositories.interfaces import UnitOfWork
from app.schemas import (
    DeviceDeleteOut,
    DeviceOut,
    DeviceUpdateIn,
    MetricSampleOut,
    RunningAppOut,
    SuccessEnvelope,
    UserRole,
)
from app.services.device_service import DeviceService

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("", response_model=SuccessEnvelope[list[DeviceOut]])
def list_devices(
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[list[DeviceOut]]:
    return DeviceService(uow).list_devices().envelope()


@router.get("/{device_id}", response_model=SuccessEnvelope[DeviceOut])
def get_device(
    device_id: str,
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[DeviceOut]:
    return DeviceService(uow).get_device(device_id).envelope()


@router.patch("/{device_id}", response_model=SuccessEnvelope[DeviceOut])
def update_device(
    device_id: str,
    payload: DeviceUpdateIn,
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[DeviceOut]:
    device = DeviceService(uow).update_device(device_id, payload.name)
    return SuccessEnvelope(data=device)


@router.delete("/{device_id}", response_model=SuccessEnvelope[DeviceDeleteOut])
def delete_device(
    device_id: str,
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[DeviceDeleteOut]:
    result = DeviceService(uow).delete_device(device_id)
    return SuccessEnvelope(data=result)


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
    return DeviceService(uow).get_metric_history(device_id, hours=hours).envelope()


@router.get(
    "/{device_id}/apps",
    response_model=SuccessEnvelope[list[RunningAppOut]],
)
def get_apps(
    device_id: str,
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[list[RunningAppOut]]:
    return DeviceService(uow).get_running_apps(device_id).envelope()
