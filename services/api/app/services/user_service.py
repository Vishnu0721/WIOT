from pymongo.errors import PyMongoError

from app.config import get_settings
from app.errors import AppError
from app.repositories.interfaces import UnitOfWork
from app.repositories.mongo.client import explain_mongo_error
from app.schemas import UserOut, UserRole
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

    def delete_viewer(self, *, actor_id: str, user_id: str) -> dict:
        """Admin-only: remove a Viewer account. Never deletes Admin or self."""
        try:
            users = resolve_user_repository(self._uow, self._settings)
            target = users.get_record_by_id(user_id)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if target is None:
            raise AppError("NOT_FOUND", "User not found.", status_code=404)
        if target.id == actor_id:
            raise AppError(
                "FORBIDDEN",
                "You cannot remove your own account.",
                status_code=403,
            )
        if target.role != UserRole.VIEWER:
            raise AppError(
                "FORBIDDEN",
                "Only Viewer accounts can be removed.",
                status_code=403,
            )

        try:
            deleted = users.delete(user_id)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not remove user: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if not deleted:
            raise AppError("NOT_FOUND", "User not found.", status_code=404)

        return {
            "id": user_id,
            "email": str(target.email).strip().lower(),
            "deleted": True,
        }
