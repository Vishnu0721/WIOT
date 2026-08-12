from fastapi import APIRouter, Depends

from app.deps import AuthenticatedUser, get_current_user, get_uow, require_roles
from app.repositories.interfaces import UnitOfWork
from app.schemas import (
    CommandCreateIn,
    CommandDeleteOut,
    CommandOut,
    SuccessEnvelope,
    UserRole,
)
from app.services.command_service import CommandService

router = APIRouter(prefix="/devices/{device_id}/commands", tags=["commands"])


@router.get("", response_model=SuccessEnvelope[list[CommandOut]])
def list_commands(
    device_id: str,
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[list[CommandOut]]:
    return SuccessEnvelope(data=CommandService(uow).list_for_device(device_id))


@router.post("", response_model=SuccessEnvelope[CommandOut])
def queue_command(
    device_id: str,
    payload: CommandCreateIn,
    current: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[CommandOut]:
    command = CommandService(uow).queue(device_id, payload, current.user)
    return SuccessEnvelope(data=command)


@router.delete("/{command_id}", response_model=SuccessEnvelope[CommandDeleteOut])
def delete_command(
    device_id: str,
    command_id: str,
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[CommandDeleteOut]:
    result = CommandService(uow).delete_for_device(device_id, command_id)
    return SuccessEnvelope(data=result)
