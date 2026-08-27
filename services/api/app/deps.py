from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.interfaces import UnitOfWork
from app.repositories.memory.store import MemoryUnitOfWork, seed_memory_uow
from app.repositories.mongo.client import explain_mongo_error
from app.schemas import UserOut, UserRole
from app.security.tokens import decode_access_token
from app.services.user_access import resolve_user_repository

_bearer = HTTPBearer(auto_error=False)
_uow: MemoryUnitOfWork | None = None


def get_uow() -> UnitOfWork:
    global _uow
    if _uow is None:
        settings = get_settings()
        _uow = MemoryUnitOfWork()
        seed_memory_uow(_uow, include_demo_fleet=settings.demo_fleet)
    return _uow


@dataclass(frozen=True)
class AuthenticatedUser:
    user: UserOut
    token: str


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
    uow: UnitOfWork = Depends(get_uow),
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_REQUIRED", "message": "Bearer token required."},
        )
    try:
        payload = decode_access_token(credentials.credentials, settings)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_INVALID", "message": str(exc)},
        ) from exc

    user_id = str(payload.get("sub", ""))
    try:
        user = resolve_user_repository(uow, settings).get_by_id(user_id)
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "MONGO_UNAVAILABLE",
                "message": f"Could not read users: {explain_mongo_error(exc)}",
            },
        ) from exc
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_INVALID", "message": "User no longer exists."},
        )
    return AuthenticatedUser(user=user, token=credentials.credentials)


def require_roles(*roles: UserRole):
    allowed = set(roles)

    def _dependency(
        current: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if current.user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "FORBIDDEN",
                    "message": "You do not have permission for this action.",
                },
            )
        return current

    return _dependency


def require_agent_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    settings: Settings = Depends(get_settings),
) -> None:
    if not x_api_key or x_api_key != settings.agent_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "AGENT_AUTH_INVALID",
                "message": "Valid X-API-Key required for agent endpoints.",
            },
        )
