"""Portal device-action catalog overrides (Phase 3).

Defaults live in the web JSON catalog. This store only holds admin
overrides keyed by action id — merged client-side (and later API-side).
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import (
    get_mongo_client,
    is_mongo_configured,
)
from app.schemas import (
    DeviceActionOverrideOut,
    DeviceActionOverridesOut,
    DevicePlatform,
)

logger = logging.getLogger("wiot.api.portal_device_actions")

_DOC_ID = "device_actions"
_lock = threading.Lock()
_memory: dict[str, Any] = {"overrides": [], "updatedAt": None}

# Must stay aligned with apps/web/src/config/device-actions.json ids.
_KNOWN_ACTION_IDS = frozenset(
    {
        "restart",
        "ota",
        "rdp_reset",
        "execute_shell",
        "start_process",
        "free_cpu",
        "shutdown",
    }
)


def _collection(settings: Settings):
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database]["portal_device_actions"]


def _as_str_list(value: Any, *, lower: bool = False) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        text = item.strip()
        if not text:
            continue
        out.append(text.lower() if lower else text)
    return out


def _optional_str_list(
    raw: dict[str, Any],
    *keys: str,
    lower: bool = False,
) -> list[str] | None:
    for key in keys:
        if key in raw:
            return _as_str_list(raw.get(key), lower=lower)
    return None


def normalize_override(raw: Any) -> DeviceActionOverrideOut | None:
    """Drop invalid rows; never invent new action ids outside the known set."""
    if not isinstance(raw, dict):
        return None
    action_id = str(raw.get("id") or "").strip()
    if not action_id or action_id not in _KNOWN_ACTION_IDS:
        return None

    platforms: list[DevicePlatform] | None = None
    if "platforms" in raw:
        parsed: list[DevicePlatform] = []
        for item in raw.get("platforms") or []:
            try:
                parsed.append(DevicePlatform(str(item)))
            except ValueError:
                continue
        platforms = parsed

    label = raw.get("label")
    label_out = (
        label.strip()
        if isinstance(label, str) and label.strip()
        else None
    )

    enabled = raw.get("enabled") if "enabled" in raw else None
    admin_only = None
    if "adminOnly" in raw or "admin_only" in raw:
        value = raw.get("adminOnly", raw.get("admin_only"))
        admin_only = value if isinstance(value, bool) else None

    sort_order = None
    if "sortOrder" in raw or "sort_order" in raw:
        value = raw.get("sortOrder", raw.get("sort_order"))
        if isinstance(value, int) or (
            isinstance(value, float) and value.is_integer()
        ):
            sort_order = int(value)

    icon = None
    if "icon" in raw and isinstance(raw.get("icon"), str):
        icon = raw["icon"].strip() or None

    return DeviceActionOverrideOut(
        id=action_id,
        label=label_out,
        enabled=enabled if isinstance(enabled, bool) else None,
        platforms=platforms,
        requiresCapabilities=_optional_str_list(
            raw, "requiresCapabilities", "requires_capabilities"
        ),
        excludeDeviceIds=_optional_str_list(
            raw, "excludeDeviceIds", "exclude_device_ids"
        ),
        excludeTags=_optional_str_list(
            raw, "excludeTags", "exclude_tags", lower=True
        ),
        adminOnly=admin_only,
        sortOrder=sort_order,
        icon=icon,
        commandType=None,
    )


def _rows_from_storage(raw_overrides: Any) -> list[DeviceActionOverrideOut]:
    if not isinstance(raw_overrides, list):
        return []
    by_id: dict[str, DeviceActionOverrideOut] = {}
    for item in raw_overrides:
        normalized = normalize_override(item)
        if normalized:
            by_id[normalized.id] = normalized
    return list(by_id.values())


def get_device_action_overrides(
    settings: Settings | None = None,
) -> DeviceActionOverridesOut:
    cfg = settings or get_settings()
    if is_mongo_configured(cfg):
        try:
            doc = _collection(cfg).find_one({"_id": _DOC_ID})
            if doc:
                updated = doc.get("updatedAt")
                updated_at = (
                    updated
                    if isinstance(updated, datetime)
                    else None
                )
                return DeviceActionOverridesOut(
                    overrides=_rows_from_storage(doc.get("overrides")),
                    updatedAt=updated_at,
                )
        except PyMongoError:
            logger.exception(
                "Could not read device-action overrides; using memory/defaults"
            )
    with _lock:
        updated = _memory.get("updatedAt")
        return DeviceActionOverridesOut(
            overrides=_rows_from_storage(_memory.get("overrides")),
            updatedAt=updated if isinstance(updated, datetime) else None,
        )


def replace_device_action_overrides(
    overrides: list[Any],
    settings: Settings | None = None,
) -> DeviceActionOverridesOut:
    """Replace the override set (admin). Empty list clears customizations."""
    cfg = settings or get_settings()
    normalized = _rows_from_storage(overrides)
    # Reject unknown commandType if a client still sends it — strip only.
    payload_rows = [row.model_dump(by_alias=True, exclude_none=True) for row in normalized]
    now = datetime.now(timezone.utc)
    payload = {"overrides": payload_rows, "updatedAt": now}

    if is_mongo_configured(cfg):
        try:
            _collection(cfg).update_one(
                {"_id": _DOC_ID},
                {"$set": payload},
                upsert=True,
            )
        except PyMongoError:
            logger.exception("Could not save device-action overrides")
            raise

    with _lock:
        _memory["overrides"] = payload_rows
        _memory["updatedAt"] = now

    return DeviceActionOverridesOut(overrides=normalized, updatedAt=now)