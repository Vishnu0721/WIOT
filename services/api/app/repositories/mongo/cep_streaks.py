"""Durable CEP consecutive-eval streaks (survives API restart)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import get_cep_streaks_collection

logger = logging.getLogger("wiot.api.mongo.cep_streaks")

_indexes_ready = False


def _ensure_indexes(settings: Settings) -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    collection = get_cep_streaks_collection(settings)
    try:
        collection.create_index(
            [("deviceId", ASCENDING), ("ruleId", ASCENDING)],
            unique=True,
        )
        _indexes_ready = True
    except PyMongoError as exc:
        logger.warning("Could not ensure cep_streaks indexes: %s", exc)


class MongoCepStreakRepository:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        _ensure_indexes(self._settings)

    def get_streak(self, device_id: str, rule_id: str) -> int:
        collection = get_cep_streaks_collection(self._settings)
        try:
            doc = collection.find_one({"deviceId": device_id, "ruleId": rule_id})
        except PyMongoError:
            logger.exception("cep_streaks get failed")
            raise
        if doc is None:
            return 0
        try:
            return max(0, int(doc.get("streak") or 0))
        except (TypeError, ValueError):
            return 0

    def set_streak(self, device_id: str, rule_id: str, streak: int) -> None:
        collection = get_cep_streaks_collection(self._settings)
        value = max(0, int(streak))
        try:
            if value == 0:
                collection.delete_one({"deviceId": device_id, "ruleId": rule_id})
                return
            collection.replace_one(
                {"deviceId": device_id, "ruleId": rule_id},
                {
                    "deviceId": device_id,
                    "ruleId": rule_id,
                    "streak": value,
                    "updatedAt": datetime.now(timezone.utc),
                },
                upsert=True,
            )
        except PyMongoError:
            logger.exception("cep_streaks set failed")
            raise

    def delete_for_rule(self, rule_id: str) -> int:
        collection = get_cep_streaks_collection(self._settings)
        try:
            result = collection.delete_many({"ruleId": rule_id})
        except PyMongoError:
            logger.exception("cep_streaks delete_for_rule failed")
            raise
        return int(result.deleted_count or 0)
