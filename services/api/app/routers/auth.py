from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.deps import AuthenticatedUser, get_current_user, get_uow
from app.repositories.interfaces import UnitOfWork
from app.schemas import AuthSessionOut, LoginRequest, SuccessEnvelope, UserOut
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=SuccessEnvelope[AuthSessionOut])
def login(
    payload: LoginRequest,
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[AuthSessionOut]:
    session = AuthService(uow, settings).login(payload)
    return SuccessEnvelope(data=session)


@router.get("/me", response_model=SuccessEnvelope[UserOut])
def me(current: AuthenticatedUser = Depends(get_current_user)) -> SuccessEnvelope[UserOut]:
    return SuccessEnvelope(data=current.user)


@router.post("/logout", response_model=SuccessEnvelope[dict])
def logout(
    _: AuthenticatedUser = Depends(get_current_user),
) -> SuccessEnvelope[dict]:
    # Stateless JWT — client discards token. Endpoint kept for portal symmetry.
    return SuccessEnvelope(data={"loggedOut": True})
