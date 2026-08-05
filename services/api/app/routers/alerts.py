from fastapi import APIRouter, Depends

from app.deps import AuthenticatedUser, get_current_user, get_uow, require_roles
from app.repositories.interfaces import UnitOfWork
from app.schemas import AlertOut, SuccessEnvelope, UserRole
from app.services.alert_service import AlertService

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=SuccessEnvelope[list[AlertOut]])
def list_alerts(
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[list[AlertOut]]:
    return SuccessEnvelope(data=AlertService(uow).list_alerts())


@router.post("/{alert_id}/acknowledge", response_model=SuccessEnvelope[AlertOut])
def acknowledge_alert(
    alert_id: str,
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[AlertOut]:
    return SuccessEnvelope(data=AlertService(uow).acknowledge(alert_id))
