from pymongo.errors import PyMongoError

from app.config import get_settings
from app.errors import AppError
from app.repositories.interfaces import UnitOfWork
from app.repositories.mongo.client import explain_mongo_error
from app.schemas import UserOut
from app.services.user_access import resolve_user_repository


class UserService:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow
        self._settings = get_settings()

    def list_users(self) -> list[UserOut]:
        try:
            return resolve_user_repository(self._uow, self._settings).list_users()
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not list users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc
