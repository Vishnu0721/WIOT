"""Read-only device/telemetry views from OS-agent Atlas `telemetry` collection."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import (
    ensure_index,
    get_telemetry_collection,
    is_mongo_configured,
)
from app.repositories.mongo.mapper import (
    as_utc,
    derive_status,
    doc_includes_apps_snapshot,
    map_doc_to_metric_samples,
    map_doc_to_running_apps,
    map_telemetry_doc_to_device,
)
from app.schemas import DeviceOut, MetricSampleOut, RunningAppOut

logger = logging.getLogger("wiot.api.mongo.devices")

_indexes_ready = False
_LATEST_CAP = 40
_HISTORY_CAP = 2500
_LIST_MAX_TIME_MS = 12_000


class _SingleFlight:
    """Coalesce concurrent identical work onto one in-flight call."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._flight: _Flight | None = None

    def do(self, fn):  # type: ignore[no-untyped-def]
        with self._lock:
            if self._flight is not None:
                flight = self._flight
                wait = True
            else:
                flight = _Flight()
                self._flight = flight
                wait = False
        if wait:
            flight.event.wait()
            if flight.error is not None:
                raise flight.error
            return flight.value
        try:
            flight.value = fn()
            return flight.value
        except BaseException as exc:
            flight.error = exc
            raise
        finally:
            flight.event.set()
            with self._lock:
                if self._flight is flight:
                    self._flight = None


class _Flight:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.value: Any = None
        self.error: BaseException | None = None


_list_devices_flight = _SingleFlight()


def _ensure_telemetry_indexes(settings: Settings) -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    collection = get_telemetry_collection(settings)
    try:
        ensure_index(collection, [("timestamp", DESCENDING)])
        ensure_index(collection, [("device_name", ASCENDING), ("timestamp", DESCENDING)])
        ensure_index(collection, [("device_id", ASCENDING), ("timestamp", DESCENDING)])
        ensure_index(collection, [("hostname", ASCENDING), ("timestamp", DESCENDING)])
        _indexes_ready = True
    except PyMongoError as exc:
        logger.warning("Could not ensure telemetry indexes: %s", exc)

# Prefer device_name, then device_id, then hostname (P2 dual-schema).
_DEVICE_KEY_EXPR: dict[str, Any] = {
    "$let": {
        "vars": {
            "n": {
                "$trim": {
                    "input": {
                        "$convert": {
                            "input": "$device_name",
                            "to": "string",
                            "onNull": "",
                            "onError": "",
                        }
                    }
                }
            },
            "i": {
                "$trim": {
                    "input": {
                        "$convert": {
                            "input": "$device_id",
                            "to": "string",
                            "onNull": "",
                            "onError": "",
                        }
                    }
                }
            },
            "h": {
                "$trim": {
                    "input": {
                        "$convert": {
                            "input": "$hostname",
                            "to": "string",
                            "onNull": "",
                            "onError": "",
                        }
                    }
                }
            },
        },
        "in": {
            "$cond": [
                {"$gt": [{"$strLenCP": "$$n"}, 0]},
                "$$n",
                {
                    "$cond": [
                        {"$gt": [{"$strLenCP": "$$i"}, 0]},
                        "$$i",
                        "$$h",
                    ]
                },
            ]
        },
    }
}

# Atlas may store timestamp as BSON Date or ISO string (OS-agent).
_SORT_TS_EXPR: dict[str, Any] = {
    "$switch": {
        "branches": [
            {
                "case": {"$eq": [{"$type": "$timestamp"}, "date"]},
                "then": "$timestamp",
            },
            {
                "case": {"$eq": [{"$type": "$timestamp"}, "string"]},
                "then": {
                    "$dateFromString": {
                        "dateString": "$timestamp",
                        "onError": None,
                        "onNull": None,
                    }
                },
            },
        ],
        "default": None,
    }
}


def identity_filter(device_id: str) -> dict[str, Any]:
    """Match telemetry docs for a portal inventory id."""
    return {
        "$or": [
            {"device_name": device_id},
            {"device_id": device_id},
            {"hostname": device_id},
        ]
    }


def _identity_filter(device_id: str) -> dict[str, Any]:
    return identity_filter(device_id)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class MongoTelemetryReader:
    """Latest-per-device inventory + history from agent uploads."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def enabled(self) -> bool:
        return is_mongo_configured(self._settings)

    def list_devices(self) -> list[DeviceOut]:
        _ensure_telemetry_indexes(self._settings)
        devices = _list_devices_flight.do(self._list_devices_uncached)
        return list(devices)

    def _list_devices_uncached(self) -> list[DeviceOut]:
        collection = get_telemetry_collection(self._settings)
        # Sort on stored timestamp first so Atlas can use an index. Computed
        # `_sortTs` sorts cannot; they get slower as the running agent writes.
        pipeline: list[dict[str, Any]] = [
            {"$sort": {"timestamp": -1}},
            {
                "$addFields": {
                    "_deviceKey": _DEVICE_KEY_EXPR,
                }
            },
            {
                "$match": {
                    "_deviceKey": {"$type": "string", "$ne": ""},
                }
            },
            {"$group": {"_id": "$_deviceKey", "doc": {"$first": "$$ROOT"}}},
            {"$replaceRoot": {"newRoot": "$doc"}},
            {"$sort": {"_deviceKey": 1}},
        ]
        try:
            docs = list(
                collection.aggregate(
                    pipeline,
                    allowDiskUse=True,
                    maxTimeMS=_LIST_MAX_TIME_MS,
                )
            )
        except PyMongoError as exc:
            logger.exception("Mongo list_devices failed: %s", exc)
            raise

        devices: list[DeviceOut] = []
        for doc in docs:
            mapped = map_telemetry_doc_to_device(doc)
            if mapped is not None:
                devices.append(mapped)
        try:
            from app.repositories.mongo.device_aliases import apply_aliases

            devices = apply_aliases(devices, settings=self._settings)
        except PyMongoError:
            logger.exception("Could not apply portal device aliases")
        devices.sort(key=lambda d: d.name.lower())
        return devices

    def _latest_matching_docs(self, device_id: str, *, limit: int) -> list[dict[str, Any]]:
        collection = get_telemetry_collection(self._settings)
        _ensure_telemetry_indexes(self._settings)
        docs = list(
            collection.find(_identity_filter(device_id))
            .sort("timestamp", -1)
            .limit(limit)
        )
        docs.sort(key=lambda d: as_utc(d.get("timestamp")), reverse=True)
        return docs

    def get_device(self, device_id: str) -> DeviceOut | None:
        try:
            docs = self._latest_matching_docs(device_id, limit=_LATEST_CAP)
        except PyMongoError as exc:
            logger.exception("Mongo get_device failed: %s", exc)
            raise
        if not docs:
            return None
        mapped = map_telemetry_doc_to_device(docs[0])
        if mapped is None:
            return None
        try:
            from app.repositories.mongo.device_aliases import apply_alias, get_alias

            label = get_alias(mapped.id, settings=self._settings)
            if label:
                return apply_alias(mapped, {mapped.id: label})
            return mapped
        except PyMongoError:
            logger.exception("Could not apply portal device alias for %s", device_id)
            return mapped

    def list_history(self, device_id: str, *, since: datetime) -> list[MetricSampleOut]:
        """Return metric samples since `since`.

        Timestamps may be BSON Date *or* ISO strings (OS-agent). Filtering in
        Python after identity match avoids empty results from mixed-type `$gte`.
        """
        collection = get_telemetry_collection(self._settings)
        since_utc = _ensure_utc(since)
        try:
            _ensure_telemetry_indexes(self._settings)
            docs = list(
                collection.find(_identity_filter(device_id))
                .sort("timestamp", -1)
                .limit(_HISTORY_CAP)
            )
        except PyMongoError as exc:
            logger.exception("Mongo list_history failed: %s", exc)
            raise

        samples: list[MetricSampleOut] = []
        for doc in docs:
            raw_ts = doc.get("timestamp")
            if raw_ts is None:
                continue
            recorded = as_utc(raw_ts)
            if recorded < since_utc:
                continue
            samples.extend(map_doc_to_metric_samples(doc, device_id))
        samples.sort(key=lambda sample: sample.recorded_at)
        return samples

    def rename_device(self, device_id: str, new_name: str) -> DeviceOut | None:
        """Set portal display name only — never rewrite agent device_name/hostname."""
        label = new_name.strip()
        if not label:
            return None
        existing = self.get_device(device_id)
        if existing is None:
            return None
        from app.repositories.mongo.device_aliases import set_alias

        # Key by stable inventory id (agent identity), not the display label.
        set_alias(existing.id, label, settings=self._settings)
        updated = self.get_device(existing.id)
        if updated is None:
            # Alias write succeeded; return optimistic view if re-read blips.
            return existing.model_copy(update={"name": label})
        return updated

    def delete_device(self, device_id: str) -> int:
        """Remove telemetry for this identity and its portal display alias."""
        caller = device_id.strip()
        resolved = None
        try:
            resolved = self.get_device(caller) if caller else None
        except PyMongoError:
            resolved = None
        stable_id = (resolved.id if resolved is not None else caller).strip()
        if not caller and not stable_id:
            return 0

        collection = get_telemetry_collection(self._settings)
        try:
            # Caller key already matches device_name / device_id / hostname.
            result = collection.delete_many(_identity_filter(caller or stable_id))
        except PyMongoError as exc:
            logger.exception("Mongo delete_device failed: %s", exc)
            raise

        from app.repositories.mongo.device_aliases import delete_alias

        for key in {stable_id, caller}:
            if not key:
                continue
            try:
                delete_alias(key, settings=self._settings)
            except PyMongoError:
                logger.exception("Could not delete portal alias for %s", key)
        return int(result.deleted_count)

    def get_running_apps(self, device_id: str) -> list[RunningAppOut]:
        """Return apps from the newest telemetry doc that includes a process list.

        Prefer the latest snapshot so the detail page tracks what the agent
        just wrote — do not fall back to an older capped/stale list when a
        newer doc already has apps (including legacy name-only strings).
        """
        try:
            docs = self._latest_matching_docs(device_id, limit=_LATEST_CAP)
        except PyMongoError as exc:
            logger.exception("Mongo get_running_apps failed: %s", exc)
            raise
        if not docs:
            return []
        for doc in docs:
            if doc_includes_apps_snapshot(doc):
                return map_doc_to_running_apps(doc)
        return []

    def fleet_diagnostics(self) -> dict[str, Any]:
        """Read-only Atlas inventory stats for admin verify."""
        now = datetime.now(timezone.utc)
        collection = get_telemetry_collection(self._settings)
        settings = self._settings

        try:
            document_count = collection.count_documents({})
            portal_style_count = collection.count_documents(
                {"device_name": {"$type": "string", "$ne": ""}}
            )
            osagent_style_count = collection.count_documents(
                {
                    "device_id": {"$type": "string", "$ne": ""},
                    "$or": [
                        {"device_name": {"$exists": False}},
                        {"device_name": None},
                        {"device_name": ""},
                    ],
                }
            )
            grouped = list(
                collection.aggregate(
                    [
                        {
                            "$addFields": {
                                "_deviceKey": _DEVICE_KEY_EXPR,
                                "_sortTs": _SORT_TS_EXPR,
                            }
                        },
                        {
                            "$match": {
                                "_deviceKey": {"$type": "string", "$ne": ""},
                                "_sortTs": {"$ne": None},
                            }
                        },
                        {
                            "$group": {
                                "_id": "$_deviceKey",
                                "lastSeen": {"$max": "$_sortTs"},
                                "docCount": {"$sum": 1},
                            }
                        },
                        {"$sort": {"_id": 1}},
                    ]
                )
            )
            no_identity = max(
                0,
                document_count
                - sum(int(row.get("docCount") or 0) for row in grouped),
            )
        except PyMongoError as exc:
            logger.exception("Mongo fleet_diagnostics failed: %s", exc)
            raise

        devices: list[dict[str, Any]] = []
        newest: datetime | None = None
        for row in grouped:
            name = str(row.get("_id") or "").strip()
            if not name:
                continue
            last_seen = as_utc(row.get("lastSeen"))
            age = max(0, int((now - last_seen).total_seconds()))
            if newest is None or last_seen > newest:
                newest = last_seen
            devices.append(
                {
                    "deviceName": name,
                    "docCount": int(row.get("docCount") or 0),
                    "lastSeenAt": last_seen,
                    "ageSeconds": age,
                    "status": derive_status(last_seen).value,
                }
            )

        portal_devices = self.list_devices()
        notes: list[str] = []
        distinct = len(devices)
        if document_count > distinct:
            notes.append(
                "documentCount > distinct device keys — portal lists unique "
                "canonical identity (device_name preferred, else device_id)."
            )
        if osagent_style_count:
            notes.append(
                f"{osagent_style_count} document(s) have device_id but no "
                "device_name — portal maps them (dual-schema), but inventory "
                "keys become UUIDs and the UI shows Unnamed device. "
                "OS agent must set device_name (hostname) on every upload."
            )
            if portal_style_count == 0 and document_count > 0:
                notes.append(
                    "No documents include device_name yet — treat this as a "
                    "blocker for a readable fleet list until the agent ships "
                    "stable hostnames."
                )
        elif portal_style_count and document_count:
            notes.append(
                f"{portal_style_count} document(s) include device_name "
                "(preferred inventory key)."
            )
        if no_identity:
            notes.append(
                f"{no_identity} document(s) have no usable device_name/device_id/"
                "hostname and remain excluded."
            )
        if distinct and all(d["status"] == "offline" for d in devices):
            notes.append(
                "All distinct devices are offline by age (>15m). "
                "Dashboard avg cards fall back to last-known vitals. "
                "Agents may not be uploading."
            )
        if newest is not None:
            newest_age = int((now - newest).total_seconds())
            if newest_age > 900:
                notes.append(
                    f"Newest telemetry is {newest_age}s old — Mongo read can "
                    "still be 'live' while agents are not writing fresh docs."
                )

        return {
            "database": settings.resolved_mongodb_database,
            "collection": settings.resolved_mongodb_collection,
            "documentCount": document_count,
            "distinctDeviceNameCount": distinct,
            "portalDeviceCount": len(portal_devices),
            "missingOrInvalidDeviceNameCount": no_identity,
            "portalStyleDocCount": portal_style_count,
            "osagentStyleDocCount": osagent_style_count,
            "newestTelemetryAt": newest,
            "devices": devices,
            "notes": notes,
        }
