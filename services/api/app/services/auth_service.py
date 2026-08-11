from pymongo.errors import PyMongoError

from app.config import Settings
from app.errors import AppError
from app.repositories.interfaces import UnitOfWork
from app.repositories.mongo.client import explain_mongo_error
from app.schemas import AuthSessionOut, LoginRequest, UserOut
from app.security.passwords import verify_password
from app.security.tokens import create_access_token
from app.services.user_access import resolve_user_repository


class AuthService:
    def __init__(self, uow: UnitOfWork, settings: Settings) -> None:
        self._uow = uow
        self._settings = settings

    def login(self, payload: LoginRequest) -> AuthSessionOut:
        try:
            users = resolve_user_repository(self._uow, self._settings)
            user = users.get_by_email(str(payload.email))
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if user is None or not verify_password(payload.password, user.password_hash):
            raise AppError("AUTH_INVALID", "Invalid email or password.", status_code=401)

        token, expires_at = create_access_token(
            subject=user.id,
            role=user.role.value,
            settings=self._settings,
        )
        public_user = UserOut.model_validate(user.model_dump(by_alias=True))
        return AuthSessionOut(user=public_user, token=token, expiresAt=expires_at)
