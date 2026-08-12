"""Mongo-backed portal command history (`portal_commands`).

Isolated from the osagent backend `commands` collection (Option A).
Document shape matches portal CommandOut (camelCase aliases).
"""

from __future__ import annotations

import logging
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.interfaces import ICommandRepository
from app.repositories.mongo.client import get_portal_commands_collection
from app.schemas import CommandOut

logger = logging.getLogger("wiot.api.mongo.commands")

_indexes_ready = False
_LIST_LIMIT = 100


def _ensure_indexes(settings: Settings) -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    collection = get_portal_commands_collection(settings)
    try:
        collection.create_index([("id", ASCENDING)], unique=True)
        collection.create_index(
            [("deviceId", ASCENDING), ("createdAt", DESCENDING)]
        )
        _indexes_ready = True
    except PyMongoError as exc:
        logger.warning("Could not ensure portal_commands indexes: %s", exc)


def _doc_to_command(doc: dict[str, Any]) -> CommandOut:
    payload = {k: v for k, v in doc.items() if k != "_id"}
    if "id" not in payload and doc.get("_id") is not None:
        payload["id"] = str(doc["_id"])
    return CommandOut.model_validate(payload)


class MongoCommandRepository(ICommandRepository):
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        _ensure_indexes(self._settings)

    def create(self, command: CommandOut) -> CommandOut:
        return self.save(command)

    def list_for_device(self, device_id: str) -> list[CommandOut]:
        collection = get_portal_commands_collection(self._settings)
        try:
            docs = list(
                collection.find({"deviceId": device_id})
                .sort("createdAt", DESCENDING)
                .limit(_LIST_LIMIT)
            )
        except PyMongoError:
            logger.exception("Mongo list_for_device commands failed")
            raise
        return [_doc_to_command(doc) for doc in docs]

    def get(self, command_id: str) -> CommandOut | None:
        collection = get_portal_commands_collection(self._settings)
        try:
            doc = collection.find_one({"id": command_id})
        except PyMongoError:
            logger.exception("Mongo get command failed")
            raise
        if doc is None:
            return None
        return _doc_to_command(doc)

    def save(self, command: CommandOut) -> CommandOut:
        collection = get_portal_commands_collection(self._settings)
        payload = command.model_dump(by_alias=True, mode="json")
        try:
            collection.replace_one({"id": command.id}, payload, upsert=True)
        except PyMongoError:
            logger.exception("Mongo save command failed")
            raise
        return command

    def delete(self, command_id: str) -> bool:
        collection = get_portal_commands_collection(self._settings)
        try:
            result = collection.delete_one({"id": command_id})
        except PyMongoError:
            logger.exception("Mongo delete command failed")
            raise
        return result.deleted_count > 0
