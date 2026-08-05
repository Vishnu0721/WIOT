from app.repositories.interfaces import UnitOfWork
from app.schemas import UserOut


class UserService:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    def list_users(self) -> list[UserOut]:
        return self._uow.users.list_users()
