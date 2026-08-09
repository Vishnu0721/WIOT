"""Read-only device/telemetry views from OS-agent Atlas `telemetry` collection."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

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


class MongoTelemetryReader:
    """Latest-per-device_name inventory + history from agent uploads."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def enabled(self) -> bool:
        return is_mongo_configured(self._settings)

    def list_devices(self) -> list[DeviceOut]:
        collection = get_telemetry_collection(self._settings)
        pipeline: list[dict[str, Any]] = [
            {"$match": {"device_name": {"$type": "string", "$ne": ""}}},
            {"$sort": {"timestamp": -1}},
            {"$group": {"_id": "$device_name", "doc": {"$first": "$$ROOT"}}},
            {"$replaceRoot": {"newRoot": "$doc"}},
            {"$sort": {"device_name": 1}},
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
        collection = get_telemetry_collection(self._settings)
        try:
            doc = collection.find_one(
                {"device_name": device_id},
                sort=[("timestamp", -1)],
            )
        except PyMongoError as exc:
            logger.exception("Mongo get_device failed: %s", exc)
            raise
        if doc is None:
            return None
        return map_telemetry_doc_to_device(doc)

    def list_history(self, device_id: str, *, since: datetime) -> list[MetricSampleOut]:
        collection = get_telemetry_collection(self._settings)
        try:
            cursor = collection.find(
                {
                    "device_name": device_id,
                    "timestamp": {"$gte": since},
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
        collection = get_telemetry_collection(self._settings)
        try:
            doc = collection.find_one(
                {"device_name": device_id},
                sort=[("timestamp", -1)],
            )
        except PyMongoError as exc:
            logger.exception("Mongo get_running_apps failed: %s", exc)
            raise
        if doc is None:
            return []
        return map_doc_to_running_apps(doc)
