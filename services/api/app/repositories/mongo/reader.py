"""Read-only device/telemetry views from OS-agent Atlas `telemetry` collection."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import get_telemetry_collection, is_mongo_configured
from app.repositories.mongo.mapper import (
    map_doc_to_metric_samples,
    map_doc_to_running_apps,
    map_telemetry_doc_to_device,
)
from app.schemas import DeviceOut, MetricSampleOut, RunningAppOut

logger = logging.getLogger("wiot.api.mongo.devices")

_indexes_attempted = False

# Only the fields the mapper reads; keeps the app-name array off the wire.
_DEVICE_FIELDS: dict[str, Any] = {
    "device_name": 1,
    "timestamp": 1,
    "cpu_utilization": 1,
    "memory_utilization": 1,
    "running_threads": 1,
    "network_response_time": 1,
    "remote_desktop_connections": 1,
}

_APP_COUNT_EXPR: dict[str, Any] = {
    "$ifNull": [
        "$running_applications.count",
        {"$size": {"$ifNull": ["$running_applications.apps", []]}},
    ]
}


def _ensure_indexes(settings: Settings) -> None:
    """Index the agent's telemetry collection so reads are seeks, not scans.

    Attempted once per process: a read-only Atlas user cannot create indexes,
    and retrying would add a connection timeout to every request.
    """
    global _indexes_attempted
    if _indexes_attempted:
        return
    _indexes_attempted = True
    try:
        collection = get_telemetry_collection(settings)
        collection.create_index([("device_name", ASCENDING), ("timestamp", DESCENDING)])
        collection.create_index([("timestamp", DESCENDING)])
        logger.info("Telemetry read indexes ensured")
    except PyMongoError as exc:
        logger.warning("Could not ensure telemetry indexes (reads still work): %s", exc)


class MongoTelemetryReader:
    """Latest-per-device_name inventory + history from agent uploads."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def enabled(self) -> bool:
        return is_mongo_configured(self._settings)

    def list_devices(self) -> list[DeviceOut]:
        _ensure_indexes(self._settings)
        collection = get_telemetry_collection(self._settings)
        pipeline: list[dict[str, Any]] = [
            {"$match": {"device_name": {"$type": "string", "$ne": ""}}},
            {"$sort": {"timestamp": -1}},
            {"$group": {"_id": "$device_name", "doc": {"$first": "$$ROOT"}}},
            {"$replaceRoot": {"newRoot": "$doc"}},
            {"$sort": {"device_name": 1}},
            {
                "$project": {
                    **_DEVICE_FIELDS,
                    "running_applications": {"count": _APP_COUNT_EXPR},
                }
            },
        ]
        try:
            docs = list(collection.aggregate(pipeline))
        except PyMongoError as exc:
            logger.exception("Mongo list_devices failed: %s", exc)
            raise

        devices: list[DeviceOut] = []
        for doc in docs:
            mapped = map_telemetry_doc_to_device(doc)
            if mapped is not None:
                devices.append(mapped)
        return devices

    def get_device(self, device_id: str) -> DeviceOut | None:
        _ensure_indexes(self._settings)
        collection = get_telemetry_collection(self._settings)
        pipeline: list[dict[str, Any]] = [
            {"$match": {"device_name": device_id}},
            {"$sort": {"timestamp": -1}},
            {"$limit": 1},
            {
                "$project": {
                    **_DEVICE_FIELDS,
                    "running_applications": {"count": _APP_COUNT_EXPR},
                }
            },
        ]
        try:
            docs = list(collection.aggregate(pipeline))
        except PyMongoError as exc:
            logger.exception("Mongo get_device failed: %s", exc)
            raise
        if not docs:
            return None
        return map_telemetry_doc_to_device(docs[0])

    def device_exists(self, device_id: str) -> bool:
        """Cheap 404 check — index-only lookup, no document payload."""
        _ensure_indexes(self._settings)
        collection = get_telemetry_collection(self._settings)
        try:
            doc = collection.find_one({"device_name": device_id}, projection={"_id": 1})
        except PyMongoError as exc:
            logger.exception("Mongo device_exists failed: %s", exc)
            raise
        return doc is not None

    def list_history(self, device_id: str, *, since: datetime) -> list[MetricSampleOut]:
        _ensure_indexes(self._settings)
        collection = get_telemetry_collection(self._settings)
        try:
            cursor = collection.find(
                {
                    "device_name": device_id,
                    "timestamp": {"$gte": since},
                },
                projection={
                    "timestamp": 1,
                    "cpu_utilization": 1,
                    "memory_utilization": 1,
                    "running_threads": 1,
                    "network_response_time": 1,
                },
                sort=[("timestamp", 1)],
            )
            docs = list(cursor)
        except PyMongoError as exc:
            logger.exception("Mongo list_history failed: %s", exc)
            raise

        samples: list[MetricSampleOut] = []
        for doc in docs:
            samples.extend(map_doc_to_metric_samples(doc, device_id))
        return samples

    def get_running_apps(self, device_id: str) -> list[RunningAppOut]:
        _ensure_indexes(self._settings)
        collection = get_telemetry_collection(self._settings)
        try:
            doc = collection.find_one(
                {"device_name": device_id},
                projection={"running_applications": 1},
                sort=[("timestamp", -1)],
            )
        except PyMongoError as exc:
            logger.exception("Mongo get_running_apps failed: %s", exc)
            raise
        if doc is None:
            return []
        return map_doc_to_running_apps(doc)
