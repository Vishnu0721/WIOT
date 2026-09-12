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


@router.delete("/{user_id}", response_model=SuccessEnvelope[dict])
def delete_user(
    user_id: str,
    current: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[dict]:
    result = UserService(uow).delete_viewer(
        actor_id=current.user.id,
        user_id=user_id,
    )
    return SuccessEnvelope(data=result)
