"""Mongo-backed alert store (Phase P1 — threshold alerts from live telemetry)."""

from __future__ import annotations

import logging
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.interfaces import IAlertRepository
from app.repositories.mongo.client import get_alerts_collection
from app.schemas import AlertOut

logger = logging.getLogger("wiot.api.mongo.alerts")

_indexes_ready = False


def _ensure_indexes(settings: Settings) -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    collection = get_alerts_collection(settings)
    try:
        collection.create_index([("createdAt", DESCENDING)])
        collection.create_index(
            [("deviceId", ASCENDING), ("title", ASCENDING), ("acknowledged", ASCENDING)]
        )
        collection.create_index(
            [("deviceId", ASCENDING), ("ruleId", ASCENDING), ("acknowledged", ASCENDING)]
        )
        _indexes_ready = True
    except PyMongoError as exc:
        logger.warning("Could not ensure alert indexes: %s", exc)


def _doc_to_alert(doc: dict[str, Any]) -> AlertOut:
    payload = {k: v for k, v in doc.items() if k != "_id"}
    if "id" not in payload and doc.get("_id") is not None:
        payload["id"] = str(doc["_id"])
    return AlertOut.model_validate(payload)


class MongoAlertRepository(IAlertRepository):
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        _ensure_indexes(self._settings)

    def list_alerts(self) -> list[AlertOut]:
        collection = get_alerts_collection(self._settings)
        try:
            docs = list(collection.find({}).sort("createdAt", DESCENDING))
        except PyMongoError:
            logger.exception("Mongo list_alerts failed")
            raise
        return [_doc_to_alert(doc) for doc in docs]

    def get_alert(self, alert_id: str) -> AlertOut | None:
        collection = get_alerts_collection(self._settings)
        try:
            doc = collection.find_one({"id": alert_id})
        except PyMongoError:
            logger.exception("Mongo get_alert failed")
            raise
        if doc is None:
            return None
        return _doc_to_alert(doc)

    def save_alert(self, alert: AlertOut) -> AlertOut:
        collection = get_alerts_collection(self._settings)
        payload = alert.model_dump(by_alias=True, mode="json")
        try:
            collection.replace_one({"id": alert.id}, payload, upsert=True)
        except PyMongoError:
            logger.exception("Mongo save_alert failed")
            raise
        return alert

    def delete_for_device(self, device_id: str) -> int:
        collection = get_alerts_collection(self._settings)
        try:
            result = collection.delete_many({"deviceId": device_id})
        except PyMongoError:
            logger.exception("Mongo delete_for_device alerts failed")
            raise
        return int(result.deleted_count)

    def find_open_alert(self, device_id: str, title: str) -> AlertOut | None:
        """Return an unacknowledged alert for the same device + title (dedupe)."""
        collection = get_alerts_collection(self._settings)
        try:
            doc = collection.find_one(
                {
                    "deviceId": device_id,
                    "title": title,
                    "acknowledged": False,
                },
                sort=[("createdAt", DESCENDING)],
            )
        except PyMongoError:
            logger.exception("Mongo find_open_alert failed")
            raise
        if doc is None:
            return None
        return _doc_to_alert(doc)

    def find_open_for_rule(self, device_id: str, rule_id: str) -> AlertOut | None:
        """Return an unacknowledged alert for the same device + CEP rule (dedupe)."""
        collection = get_alerts_collection(self._settings)
        try:
            doc = collection.find_one(
                {
                    "deviceId": device_id,
                    "ruleId": rule_id,
                    "acknowledged": False,
                },
                sort=[("createdAt", DESCENDING)],
            )
        except PyMongoError:
            logger.exception("Mongo find_open_for_rule failed")
            raise
        if doc is None:
            return None
        return _doc_to_alert(doc)
