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
    set_process_priority: { "command": "set_process_priority", "device_id", "command_id", "pid"|"name", "priority" }
    execute_shell:    { "command": "execute_shell", "device_id", "command_id", "target", "args"? }
    start_process:    { "command": "start_process", "device_id", "command_id", "executable", "args"? }
    free_cpu:         { "command": "free_cpu", "device_id", "command_id", "threshold", "limit", "action" }

`command_id` is additive so the agent can ignore duplicate deliveries.

Delivery waits up to WIOT_AGENT_WEBHOOK_TIMEOUT_SECONDS (default 20s):
  - Connect failures are retried within that window (agent may still be starting).
  - Once the POST may have reached the agent (read/timeout after send), do not retry.
"""

from __future__ import annotations

import logging
import re
import threading
import time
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
    priority: str | None = None


@dataclass(frozen=True)
class ShellCommand:
    target: str
    args: str = ""


@dataclass(frozen=True)
class StartProcessCommand:
    executable: str
    args: str = ""


@dataclass(frozen=True)
class FreeCpuCommand:
    threshold: float
    limit: int
    action: str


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
        CommandType.SET_PROCESS_PRIORITY,
    }
)

_VALID_PRIORITIES = frozenset({"idle", "low", "normal", "high"})
_VALID_FREE_CPU_ACTIONS = frozenset({"suspend", "stop", "kill"})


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


def validate_process_priority_target(
    *,
    pid: int | None,
    name: str | None,
    priority: str | None,
) -> ProcessTarget:
    base = validate_process_target(pid=pid, name=name, force=False)
    clean = (priority or "").strip().lower()
    if clean not in _VALID_PRIORITIES:
        raise ValueError("processPriority must be idle, low, normal, or high.")
    return ProcessTarget(
        pid=base.pid,
        name=base.name,
        force=False,
        priority=clean,
    )


def validate_shell_command(*, target: str | None, args: str | None) -> ShellCommand:
    clean_target = (target or "").strip()
    if not clean_target:
        raise ValueError("execute_shell requires shellTarget.")
    return ShellCommand(target=clean_target, args=(args or "").strip())


def validate_start_process_command(
    *,
    executable: str | None,
    args: str | None,
) -> StartProcessCommand:
    clean_exe = (executable or "").strip()
    if not clean_exe:
        raise ValueError("start_process requires processExecutable.")
    return StartProcessCommand(executable=clean_exe, args=(args or "").strip())


def validate_free_cpu_command(
    *,
    threshold: float | None,
    limit: int | None,
    action: str | None,
) -> FreeCpuCommand:
    if threshold is None:
        raise ValueError("free_cpu requires freeCpuThreshold (1–100).")
    if limit is None or limit < 1:
        raise ValueError("free_cpu requires freeCpuLimit (≥ 1).")
    clean_action = (action or "").strip().lower()
    if clean_action not in _VALID_FREE_CPU_ACTIONS:
        raise ValueError("freeCpuAction must be suspend, stop, or kill.")
    return FreeCpuCommand(threshold=float(threshold), limit=int(limit), action=clean_action)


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
    if command_type == CommandType.SET_PROCESS_PRIORITY:
        return "set_process_priority"
    if command_type == CommandType.EXECUTE_SHELL:
        return "execute_shell"
    if command_type == CommandType.START_PROCESS:
        return "start_process"
    if command_type == CommandType.FREE_CPU:
        return "free_cpu"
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


def _target_from_registry_doc(doc: dict[str, Any] | None) -> AgentWebhookTarget | None:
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


def _registry_doc_via_telemetry(
    wanted: str,
    *,
    devices,
    cfg: Settings,
) -> dict[str, Any] | None:
    """Map portal inventory id → WIOT device_id via recent telemetry, then registry."""
    telemetry = get_telemetry_collection(cfg)
    samples = list(
        telemetry.find(identity_filter(wanted)).sort("timestamp", -1).limit(50)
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
            return doc
    return None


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
        target = _target_from_registry_doc(doc)
        if target is not None:
            return target

        # Direct match had empty/bad webhook — try WIOT id via telemetry.
        fallback_doc = _registry_doc_via_telemetry(
            wanted,
            devices=devices,
            cfg=cfg,
        )
        return _target_from_registry_doc(fallback_doc)
    except PyMongoError:
        logger.exception("Failed resolving agent webhook target for %s", portal_device_id)
        raise


def deliver_command_to_agent(
    *,
    portal_device_id: str,
    command_type: CommandType,
    settings: Settings | None = None,
    ota: OtaPackage | None = None,
    process: ProcessTarget | None = None,
    shell: ShellCommand | None = None,
    start_process: StartProcessCommand | None = None,
    free_cpu: FreeCpuCommand | None = None,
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

    if command_type == CommandType.EXECUTE_SHELL and shell is None:
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message="execute_shell requires shellTarget.",
        )

    if command_type == CommandType.START_PROCESS and start_process is None:
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message="start_process requires processExecutable.",
        )

    if command_type == CommandType.FREE_CPU and free_cpu is None:
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message="free_cpu requires threshold, limit, and action.",
        )

    if command_type == CommandType.SET_PROCESS_PRIORITY and (
        process is None or not process.priority
    ):
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message="set_process_priority requires pid/name and priority.",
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
        if command_type == CommandType.SET_PROCESS_PRIORITY and process.priority:
            payload["priority"] = process.priority
    if shell is not None:
        payload["target"] = shell.target
        if shell.args:
            payload["args"] = shell.args
    if start_process is not None:
        payload["executable"] = start_process.executable
        if start_process.args:
            payload["args"] = start_process.args
    if free_cpu is not None:
        payload["threshold"] = free_cpu.threshold
        payload["limit"] = free_cpu.limit
        payload["action"] = free_cpu.action

    timeout_budget = float(cfg.agent_webhook_timeout_seconds)
    connect_cap = min(3.0, timeout_budget)
    retry_pause = 1.5
    deadline = time.monotonic() + timeout_budget

    client = _get_http_client()
    response: httpx.Response | None = None
    last_error: BaseException | None = None
    attempt = 0
    # Retry connect failures within the wait window. Never re-POST after the
    # request may have reached the agent (read timeout / post-send errors).
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        attempt += 1
        timeout = httpx.Timeout(
            connect=min(connect_cap, remaining),
            read=remaining,
            write=min(10.0, remaining),
            pool=min(connect_cap, remaining),
        )
        try:
            response = client.post(
                url, json=payload, headers=headers, timeout=timeout
            )
            last_error = None
            break
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            last_error = exc
            remaining = deadline - time.monotonic()
            if remaining <= 0.05:
                break
            pause = min(retry_pause, remaining)
            logger.warning(
                "Agent webhook connect failed (attempt %s, %.1fs left), "
                "retrying in %.1fs: %s",
                attempt,
                remaining,
                pause,
                exc,
            )
            time.sleep(pause)
            continue
        except httpx.TimeoutException as exc:
            # Connection may have succeeded; agent might already be running.
            last_error = exc
            logger.warning(
                "Agent webhook timed out after send at %s (waited up to %.0fs): %s",
                url,
                timeout_budget,
                exc,
            )
            break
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
        if isinstance(last_error, httpx.TimeoutException) and not isinstance(
            last_error, (httpx.ConnectTimeout,)
        ):
            message = (
                f"No response from agent webhook at {url} within "
                f"{timeout_budget:.0f}s (agent may already be running the "
                f"command). Last error: {last_error}.{extra}"
            ).strip()
        else:
            message = (
                f"Could not reach agent webhook at {url} within "
                f"{timeout_budget:.0f}s: {last_error}.{extra}"
            ).strip()
        return AgentDeliveryResult(
            ok=False,
            status_code=None,
            message=message,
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
