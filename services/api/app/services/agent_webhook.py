"""Resolve OS-agent webhook targets and deliver allow-listed commands.

Matches the osagent contract:
  POST {webhook_url}/command
  Header: X-Auth-Token (optional if agent has WEBHOOK_AUTH_TOKEN unset)
  Body:
    restart:          { "command": "restart", "device_id": "…", "command_id": "…" }
    shutdown:         { "command": "shutdown", "device_id": "…", "command_id": "…" }
    ota:              { "command": "ota_update", "device_id": "…", "command_id", "version", "url", "sha256" }
    rdp_reset:        { "command": "rdp_reset", "device_id": "…", "command_id": "…" }
                      (may 403 if agent does not allow-list it)
    stop_process:     { "command": "stop_process", "device_id", "command_id", "pid"|"name", "force"? }
    suspend_process:  { "command": "suspend_process", "device_id", "command_id", "pid"|"name" }
    resume_process:   { "command": "resume_process", "device_id", "command_id", "pid"|"name" }

Portal does not expose execute_shell / start_process / set_process_priority / free_cpu
(allow-list opaque or weak fleet UX).

`command_id` is additive so the agent can ignore duplicate deliveries. Do not retry
after the POST may have reached the agent (timeouts are not retried).
"""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import (
    ensure_index,
    get_devices_collection,
    get_telemetry_collection,
    is_mongo_configured,
)
from app.repositories.mongo.reader import identity_filter
from app.schemas import CommandType

logger = logging.getLogger("wiot.api.agent_webhook")

_OTA_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_OTA_SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}

_http_client: httpx.Client | None = None
_http_lock = threading.Lock()
_registry_indexes_ready = False


@dataclass(frozen=True)
class AgentWebhookTarget:
    agent_device_id: str
    webhook_url: str


@dataclass(frozen=True)
class OtaPackage:
    version: str
    url: str
    sha256: str


@dataclass(frozen=True)
class ProcessTarget:
    pid: int | None = None
    name: str | None = None
    force: bool = False


@dataclass(frozen=True)
class AgentDeliveryResult:
    ok: bool
    status_code: int | None
    message: str
    agent_body: dict[str, Any] | None = None


_PROCESS_COMMANDS = frozenset(
    {
        CommandType.STOP_PROCESS,
        CommandType.SUSPEND_PROCESS,
        CommandType.RESUME_PROCESS,
    }
)


def _normalize_webhook_base(url: str) -> str:
    return url.strip().rstrip("/")


def webhook_command_url(base: str) -> str:
    """Build POST URL. Agents that already stored …/command are not doubled."""
    cleaned = _normalize_webhook_base(base)
    if cleaned.lower().endswith("/command"):
        return cleaned
    return f"{cleaned}/command"


def webhook_url_is_usable(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def webhook_host_is_loopback(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in _LOOPBACK_HOSTS


def validate_ota_package(
    *,
    version: str | None,
    url: str | None,
    sha256: str | None,
    settings: Settings | None = None,
) -> OtaPackage:
    """Validate OTA fields against the OS agent ota_update contract."""
    cfg = settings or get_settings()
    ver = (version or "").strip()
    package_url = (url or "").strip()
    digest = (sha256 or "").strip().lower()

    if not _OTA_VERSION_RE.match(ver):
        raise ValueError("OTA version must look like 1.2.3")
    if not package_url:
        raise ValueError("OTA url is required")
    parsed = urlparse(package_url)
    if parsed.scheme != "https":
        raise ValueError("OTA packages must be served over HTTPS")
    if not parsed.hostname:
        raise ValueError("OTA url has no host")
    allowed = cfg.resolved_ota_allowed_hosts
    if allowed and parsed.hostname.lower() not in allowed:
        raise ValueError(
            f"OTA host '{parsed.hostname}' is not in WIOT_OTA_ALLOWED_HOSTS"
        )
    if not _OTA_SHA256_RE.match(digest):
        raise ValueError("OTA sha256 must be a 64-character hex digest")

    return OtaPackage(version=ver, url=package_url, sha256=digest)


def validate_process_target(
    *,
    pid: int | None,
    name: str | None,
    force: bool | None = None,
) -> ProcessTarget:
    """Require pid and/or process name for stop/suspend/resume."""
    clean_name = (name or "").strip()
    if pid is None and not clean_name:
        raise ValueError("Process commands require processPid and/or processName.")
    if pid is not None and pid < 1:
        raise ValueError("processPid must be a positive integer.")
    return ProcessTarget(pid=pid, name=clean_name or None, force=bool(force))


def _portal_type_to_agent_command(command_type: CommandType) -> str | None:
    if command_type == CommandType.RESTART:
        return "restart"
    if command_type == CommandType.SHUTDOWN:
        return "shutdown"
    if command_type == CommandType.OTA:
        return "ota_update"
    if command_type == CommandType.RDP_RESET:
        return "rdp_reset"
    if command_type == CommandType.STOP_PROCESS:
        return "stop_process"
    if command_type == CommandType.SUSPEND_PROCESS:
        return "suspend_process"
    if command_type == CommandType.RESUME_PROCESS:
        return "resume_process"
    return None


def _ensure_registry_indexes(settings: Settings) -> None:
    global _registry_indexes_ready
    if _registry_indexes_ready:
        return
    try:
        devices = get_devices_collection(settings)
        ensure_index(devices, [("device_id", ASCENDING)])
        ensure_index(devices, [("hostname", ASCENDING)])
        ensure_index(devices, [("device_name", ASCENDING)])
        _registry_indexes_ready = True
    except PyMongoError as exc:
        logger.warning("Could not ensure devices registry indexes: %s", exc)


def _get_http_client() -> httpx.Client:
    global _http_client
    with _http_lock:
        if _http_client is None or _http_client.is_closed:
            _http_client = httpx.Client(
                follow_redirects=False,
                limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
            )
        return _http_client


def close_agent_webhook_client() -> None:
    global _http_client
    with _http_lock:
        if _http_client is not None and not _http_client.is_closed:
            _http_client.close()
        _http_client = None


def resolve_agent_webhook_target(
    portal_device_id: str,
    settings: Settings | None = None,
) -> AgentWebhookTarget | None:
    """Find webhook_url + agent device_id for a portal inventory id."""
    cfg = settings or get_settings()
    if not is_mongo_configured(cfg):
        return None

    _ensure_registry_indexes(cfg)
    wanted = portal_device_id.strip()
    try:
        devices = get_devices_collection(cfg)
        doc = devices.find_one(
            {
                "$or": [
                    {"device_id": wanted},
                    {"hostname": wanted},
                    {"device_name": wanted},
                ]
            }
        )
        if doc is None:
            # Portal rows are often keyed by device_name; registry by WIOT-uuid.
            telemetry = get_telemetry_collection(cfg)
            samples = list(
                telemetry.find(identity_filter(wanted))
                .sort("timestamp", -1)
                .limit(50)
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
    if not webhook_url_is_usable(webhook_url):
        logger.warning(
            "Ignoring unusable webhook_url for %s: %s",
            agent_device_id,
            webhook_url,
        )
        return None
    return AgentWebhookTarget(agent_device_id=agent_device_id, webhook_url=webhook_url)


def deliver_command_to_agent(
    *,
    portal_device_id: str,
    command_type: CommandType,
    settings: Settings | None = None,
    ota: OtaPackage | None = None,
    process: ProcessTarget | None = None,
    command_id: str | None = None,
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

    if command_type == CommandType.OTA and ota is None:
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message="OTA delivery requires version, https url, and sha256.",
        )

    if command_type in _PROCESS_COMMANDS and process is None:
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message="Process commands require a pid and/or process name.",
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

    url = webhook_command_url(target.webhook_url)
    headers: dict[str, str] = {"Content-Type": "application/json"}
    token = cfg.resolved_webhook_auth_token
    if token:
        headers["X-Auth-Token"] = token

    payload: dict[str, Any] = {
        "command": agent_command,
        "device_id": target.agent_device_id,
    }
    if command_id:
        payload["command_id"] = command_id
    if command_type == CommandType.OTA and ota is not None:
        payload.update(
            {
                "version": ota.version,
                "url": ota.url,
                "sha256": ota.sha256,
            }
        )
    if process is not None:
        if process.pid is not None:
            payload["pid"] = process.pid
        if process.name:
            payload["name"] = process.name
        if command_type == CommandType.STOP_PROCESS:
            payload["force"] = process.force

    timeout = httpx.Timeout(cfg.agent_webhook_timeout_seconds, connect=3.0)
    client = _get_http_client()
    response: httpx.Response | None = None
    last_error: httpx.HTTPError | None = None
    # Retry connect failures only. Timeouts after send are not retried —
    # the agent may already be running the command.
    for attempt in range(2):
        try:
            response = client.post(url, json=payload, headers=headers, timeout=timeout)
            last_error = None
            break
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            last_error = exc
            if attempt == 0:
                logger.warning("Agent webhook connect failed, retrying once: %s", exc)
                continue
        except httpx.HTTPError as exc:
            last_error = exc
            break

    if response is None:
        logger.warning("Agent webhook unreachable at %s: %s", url, last_error)
        extra = ""
        if webhook_host_is_loopback(url):
            extra = (
                " The registered URL is localhost — that only works when the "
                "portal API runs on the same machine as the agent."
            )
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message=f"Could not reach agent webhook at {url}: {last_error}.{extra}".strip(),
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
        if command_type == CommandType.RDP_RESET and response.status_code == 403:
            message = (
                f"{message} — OS agent must allow-list command "
                "'rdp_reset' before Reset RDP can succeed."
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
