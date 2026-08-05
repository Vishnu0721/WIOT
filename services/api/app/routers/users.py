from fastapi import APIRouter, Depends

from app.deps import AuthenticatedUser, get_uow, require_roles
from app.repositories.interfaces import UnitOfWork
from app.schemas import SuccessEnvelope, UserOut, UserRole
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=SuccessEnvelope[list[UserOut]])
def list_users(
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[list[UserOut]]:
    return SuccessEnvelope(data=UserService(uow).list_users())
