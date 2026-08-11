"""Resolve OS-agent webhook targets and deliver allow-listed commands.

Matches the osagent contract:
  POST {webhook_url}/command
  Header: X-Auth-Token (optional if agent has WEBHOOK_AUTH_TOKEN unset)
  Body: { "command": "restart", "device_id": "<WIOT-…>" }

Only commands the agent allow-list accepts without extra package metadata
are delivered here. Portal `ota` / `rdp_reset` are rejected upstream until
those payloads exist.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import (
    get_devices_collection,
    get_telemetry_collection,
    is_mongo_configured,
)
from app.repositories.mongo.reader import identity_filter
from app.schemas import CommandType

logger = logging.getLogger("wiot.api.agent_webhook")


@dataclass(frozen=True)
class AgentWebhookTarget:
    agent_device_id: str
    webhook_url: str


@dataclass(frozen=True)
class AgentDeliveryResult:
    ok: bool
    status_code: int | None
    message: str
    agent_body: dict[str, Any] | None = None


def _portal_type_to_agent_command(command_type: CommandType) -> str | None:
    """Map portal command enums to agent allow-list names.

    Returns None when the portal type cannot be delivered with the current
    agent contract (missing fields or not allow-listed).
    """
    if command_type == CommandType.RESTART:
        return "restart"
    # ota_update requires version + https url + sha256 + allowlisted host.
    # rdp_reset is not in the agent ALLOWED_COMMANDS set.
    return None


def _normalize_webhook_base(url: str) -> str:
    return url.strip().rstrip("/")


def resolve_agent_webhook_target(
    portal_device_id: str,
    settings: Settings | None = None,
) -> AgentWebhookTarget | None:
    """Find webhook_url + agent device_id for a portal inventory id."""
    cfg = settings or get_settings()
    if not is_mongo_configured(cfg):
        return None

    try:
        devices = get_devices_collection(cfg)
        doc = devices.find_one(
            {
                "$or": [
                    {"device_id": portal_device_id},
                    {"hostname": portal_device_id},
                    {"device_name": portal_device_id},
                ]
            }
        )
        if doc is None:
            # Portal rows are often keyed by device_name; registry by WIOT-uuid.
            telemetry = get_telemetry_collection(cfg)
            samples = list(
                telemetry.find(identity_filter(portal_device_id)).limit(50)
            )
            agent_ids: list[str] = []
            for sample in samples:
                raw = sample.get("device_id") or sample.get("deviceId")
                if raw is None:
                    continue
                text = str(raw).strip()
                if text and text not in agent_ids:
                    agent_ids.append(text)
            for agent_id in agent_ids:
                doc = devices.find_one({"device_id": agent_id})
                if doc is not None:
                    break
    except PyMongoError:
        logger.exception("Failed resolving agent webhook target for %s", portal_device_id)
        raise

    if not doc:
        return None

    webhook_url = _normalize_webhook_base(str(doc.get("webhook_url") or ""))
    agent_device_id = str(doc.get("device_id") or "").strip()
    if not webhook_url or not agent_device_id:
        return None
    return AgentWebhookTarget(agent_device_id=agent_device_id, webhook_url=webhook_url)


def deliver_command_to_agent(
    *,
    portal_device_id: str,
    command_type: CommandType,
    settings: Settings | None = None,
) -> AgentDeliveryResult:
    """POST the command to the registered agent webhook listener."""
    cfg = settings or get_settings()
    agent_command = _portal_type_to_agent_command(command_type)
    if agent_command is None:
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message=(
                f'Command type "{command_type.value}" cannot be delivered to the '
                "OS agent with the current allow-list/payload contract."
            ),
        )

    target = resolve_agent_webhook_target(portal_device_id, cfg)
    if target is None:
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message=(
                "No agent webhook URL is registered for this device. "
                "The OS agent must register with a webhook_url in the Mongo "
                "`devices` collection (same flow as osagent /api/devices/register)."
            ),
        )

    url = f"{target.webhook_url}/command"
    headers: dict[str, str] = {"Content-Type": "application/json"}
    token = cfg.resolved_webhook_auth_token
    if token:
        headers["X-Auth-Token"] = token

    payload = {
        "command": agent_command,
        "device_id": target.agent_device_id,
    }

    try:
        with httpx.Client(timeout=cfg.agent_webhook_timeout_seconds) as client:
            response = client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        logger.warning("Agent webhook unreachable at %s: %s", url, exc)
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message=f"Could not reach agent webhook at {url}: {exc}",
        )

    body: dict[str, Any] | None
    try:
        parsed = response.json()
        body = parsed if isinstance(parsed, dict) else {"raw": parsed}
    except ValueError:
        body = {"raw": (response.text or "")[:500]}

    if response.status_code >= 400:
        detail = body.get("error") if body else None
        message = (
            str(detail)
            if detail
            else f"Agent rejected command (HTTP {response.status_code})."
        )
        return AgentDeliveryResult(
            ok=False,
            status_code=response.status_code,
            message=message,
            agent_body=body,
        )

    success = True
    message = "Delivered to agent."
    if body is not None:
        if "success" in body:
            success = bool(body.get("success"))
        if body.get("message"):
            message = str(body["message"])

    return AgentDeliveryResult(
        ok=success,
        status_code=response.status_code,
        message=message,
        agent_body=body,
    )
