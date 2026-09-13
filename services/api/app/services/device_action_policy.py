"""
Server-side device action policy (Phase 4).

Mirrors apps/web deviceActions resolver:
- Defaults: app/config/device_actions.json
- Overrides: portal_device_actions store (Phase 3)
- Legacy: device.capabilities is None → do not gate on requiresCapabilities
- Commands absent from the catalog (e.g. stop_process) stay allowed by
  existing CommandService validation — catalog only gates listed actions.

See app/config/DEVICE_ACTIONS.md for platform notes.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.errors import AppError
from app.schemas import CommandType, DeviceOut, DevicePlatform, UserOut, UserRole
from app.services.portal_device_actions import get_device_action_overrides

logger = logging.getLogger("wiot.api.device_action_policy")

_CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "device_actions.json"


@lru_cache(maxsize=1)
def _load_default_actions() -> tuple[dict[str, Any], ...]:
    try:
        raw = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception("Could not load device_actions.json; using empty catalog")
        return tuple()
    rows = raw.get("actions") if isinstance(raw, dict) else None
    if not isinstance(rows, list):
        return tuple()
    out: list[dict[str, Any]] = []
    for row in rows:
        if isinstance(row, dict) and row.get("id") and row.get("commandType"):
            out.append(dict(row))
    return tuple(out)


def _merge_actions() -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {
        str(row["id"]): dict(row) for row in _load_default_actions()
    }
    try:
        overrides = get_device_action_overrides().overrides
    except Exception:  # noqa: BLE001 — never block queue on override read failure
        logger.exception("Override read failed; using JSON defaults only")
        overrides = []

    for patch in overrides:
        action_id = patch.id
        current = by_id.get(action_id)
        if current is None:
            continue
        data = patch.model_dump(by_alias=True, exclude_none=True)
        data.pop("commandType", None)
        data.pop("id", None)
        if "platforms" in data and data["platforms"] is not None:
            data["platforms"] = [
                p.value if isinstance(p, DevicePlatform) else str(p)
                for p in data["platforms"]
            ]
        current.update(data)
        by_id[action_id] = current
    return list(by_id.values())


def _actions_for_command_type(command_type: CommandType) -> list[dict[str, Any]]:
    wanted = command_type.value
    return [
        row
        for row in _merge_actions()
        if str(row.get("commandType")) == wanted
    ]


def is_legacy_capabilities(capabilities: dict[str, bool] | None) -> bool:
    return capabilities is None


def command_allowed_for_device(
    *,
    device: DeviceOut,
    command_type: CommandType,
    requested_by: UserOut,
) -> tuple[bool, str | None]:
    """
    Return (allowed, reason_if_denied).
    If the command type is not in the catalog, allow (non-catalog commands).
    """
    matches = _actions_for_command_type(command_type)
    if not matches:
        return True, None

    candidates = [row for row in matches if row.get("enabled") is not False]
    if not candidates:
        return False, f'Command "{command_type.value}" is disabled in the action catalog.'

    last_reason = f'Command "{command_type.value}" is not allowed for this device.'
    for row in candidates:
        if row.get("adminOnly", True) and requested_by.role != UserRole.ADMIN:
            last_reason = f'Command "{command_type.value}" requires an admin account.'
            continue

        platforms = row.get("platforms") or []
        platform_values = {
            p.value if isinstance(p, DevicePlatform) else str(p) for p in platforms
        }
        if platform_values and device.platform.value not in platform_values:
            last_reason = (
                f'Command "{command_type.value}" is not available for '
                f"{device.platform.value} devices."
            )
            continue

        exclude_ids = row.get("excludeDeviceIds") or []
        if device.id in exclude_ids:
            last_reason = (
                f'Command "{command_type.value}" is excluded for this device id.'
            )
            continue

        exclude_tags = [str(t).lower() for t in (row.get("excludeTags") or [])]
        device_tags = {t.lower() for t in (device.tags or [])}
        if exclude_tags and any(tag in device_tags for tag in exclude_tags):
            last_reason = (
                f'Command "{command_type.value}" is excluded for this device’s tags.'
            )
            continue

        requires = row.get("requiresCapabilities") or []
        if requires and not is_legacy_capabilities(device.capabilities):
            caps = device.capabilities or {}
            admin_only = bool(row.get("adminOnly", True))
            missing: list[str] = []
            for key in requires:
                key_s = str(key)
                value = caps.get(key_s)
                if value is True:
                    continue
                if value is False:
                    missing.append(key_s)
                    continue
                # Missing key: viewer-safe actions stay allowed; admin-only need true.
                if admin_only:
                    missing.append(key_s)
            if missing:
                last_reason = (
                    f'Command "{command_type.value}" requires capabilities: '
                    + ", ".join(missing)
                )
                continue

        return True, None

    return False, last_reason


def assert_command_allowed(
    *,
    device: DeviceOut,
    command_type: CommandType,
    requested_by: UserOut,
) -> None:
    allowed, reason = command_allowed_for_device(
        device=device,
        command_type=command_type,
        requested_by=requested_by,
    )
    if allowed:
        return
    raise AppError(
        "COMMAND_NOT_ALLOWED",
        reason or "Command is not allowed for this device.",
        status_code=400,
    )


def clear_policy_cache() -> None:
    """Test helper — defaults file is cached."""
    _load_default_actions.cache_clear()
