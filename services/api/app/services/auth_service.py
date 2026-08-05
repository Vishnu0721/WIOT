from app.config import Settings
from app.errors import AppError
from app.repositories.interfaces import UnitOfWork
from app.schemas import AuthSessionOut, LoginRequest, UserOut
from app.security.passwords import verify_password
from app.security.tokens import create_access_token


class AuthService:
    def __init__(self, uow: UnitOfWork, settings: Settings) -> None:
        self._uow = uow
        self._settings = settings

    def login(self, payload: LoginRequest) -> AuthSessionOut:
        user = self._uow.users.get_by_email(str(payload.email))
        if user is None or not verify_password(payload.password, user.password_hash):
            raise AppError("AUTH_INVALID", "Invalid email or password.", status_code=401)

        token, expires_at = create_access_token(
            subject=user.id,
            role=user.role.value,
            settings=self._settings,
        )
        public_user = UserOut.model_validate(user.model_dump(by_alias=True))
        return AuthSessionOut(user=public_user, token=token, expiresAt=expires_at)
