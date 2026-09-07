"""Portal-owned display names — never rewrite agent telemetry identity."""

from __future__ import annotations

import logging

from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import (
    ensure_index,
    get_portal_device_aliases_collection,
)
from app.schemas import DeviceOut

logger = logging.getLogger("wiot.api.mongo.device_aliases")

_indexes_ready = False


def _ensure_indexes(settings: Settings) -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    collection = get_portal_device_aliases_collection(settings)
    try:
        ensure_index(collection, [("deviceId", ASCENDING)], unique=True)
        _indexes_ready = True
    except PyMongoError as exc:
        logger.warning("Could not ensure portal_device_aliases indexes: %s", exc)


def list_aliases(settings: Settings | None = None) -> dict[str, str]:
    """Return {deviceId: displayName} for all portal renames."""
    cfg = settings or get_settings()
    _ensure_indexes(cfg)
    collection = get_portal_device_aliases_collection(cfg)
    try:
        docs = list(collection.find({}))
    except PyMongoError:
        logger.exception("Mongo list device aliases failed")
        raise
    out: dict[str, str] = {}
    for doc in docs:
        device_id = str(doc.get("deviceId") or "").strip()
        label = str(doc.get("displayName") or "").strip()
        if device_id and label:
            out[device_id] = label
    return out


def get_alias(device_id: str, *, settings: Settings | None = None) -> str | None:
    """Return display name for one device, or None."""
    key = device_id.strip()
    if not key:
        return None
    cfg = settings or get_settings()
    _ensure_indexes(cfg)
    collection = get_portal_device_aliases_collection(cfg)
    try:
        doc = collection.find_one({"deviceId": key})
    except PyMongoError:
        logger.exception("Mongo get device alias failed for %s", key)
        raise
    if doc is None:
        return None
    label = str(doc.get("displayName") or "").strip()
    return label or None


def set_alias(
    device_id: str,
    display_name: str,
    *,
    settings: Settings | None = None,
) -> None:
    cfg = settings or get_settings()
    _ensure_indexes(cfg)
    key = device_id.strip()
    label = display_name.strip()
    if not key or not label:
        return
    collection = get_portal_device_aliases_collection(cfg)
    try:
        collection.update_one(
            {"deviceId": key},
            {"$set": {"deviceId": key, "displayName": label}},
            upsert=True,
        )
    except PyMongoError:
        logger.exception("Mongo set device alias failed for %s", key)
        raise


def delete_alias(device_id: str, *, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    key = device_id.strip()
    if not key:
        return
    collection = get_portal_device_aliases_collection(cfg)
    try:
        collection.delete_one({"deviceId": key})
    except PyMongoError:
        logger.exception("Mongo delete device alias failed for %s", key)
        raise


def apply_alias(device: DeviceOut, aliases: dict[str, str]) -> DeviceOut:
    """Overlay portal display name; keep id/hostname as agent identity."""
    label = aliases.get(device.id)
    if not label:
        return device
    return device.model_copy(update={"name": label})


def apply_aliases(
    devices: list[DeviceOut],
    aliases: dict[str, str] | None = None,
    *,
    settings: Settings | None = None,
) -> list[DeviceOut]:
    mapping = aliases if aliases is not None else list_aliases(settings)
    if not mapping:
        return devices
    return [apply_alias(device, mapping) for device in devices]
