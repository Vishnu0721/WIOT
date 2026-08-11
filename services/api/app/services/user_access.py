"""Resolve the active user repository (Mongo when configured, else memory)."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.repositories.interfaces import IUserRepository, UnitOfWork
from app.repositories.mongo.client import is_mongo_configured
from app.repositories.mongo.users import MongoUserRepository


def resolve_user_repository(
    uow: UnitOfWork,
    settings: Settings | None = None,
) -> IUserRepository:
    cfg = settings or get_settings()
    if is_mongo_configured(cfg):
        return MongoUserRepository(cfg)
    return uow.users
