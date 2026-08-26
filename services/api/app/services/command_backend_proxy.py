"""Proxy portal commands to the teammate Render backend.

The browser never holds ADMIN_TOKEN. Flow:

  browser (portal JWT) → this API → Render /api/send-command
                                    /api/commands/{device_id}
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import httpx

from app.config import Settings
from app.errors import AppError
from app.schemas import (
    CommandCreateIn,
    CommandOut,
    CommandStatus,
    CommandType,
)
from app.services.agent_webhook import (
    FreeCpuCommand,
    OtaPackage,
    ProcessTarget,
    ShellCommand,
    StartProcessCommand,
)

logger = logging.getLogger("wiot.api.command_backend")

_TERMINAL_OK = frozenset({"completed", "acked", "success"})
_TERMINAL_FAIL = frozenset({"failed", "error"})
_DISPATCHED = frozenset({"dispatched", "sent", "claimed"})
_PENDING = frozenset({"pending", "queued"})

# Transient gateway / cold-start failures from Render or reverse proxies.
_RETRY_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
_MAX_ATTEMPTS = 4
# Longer gaps: free-tier Render often needs a few seconds to wake.
_RETRY_BACKOFF_SEC = (0.6, 1.5, 3.0)

_client_lock = threading.Lock()
_shared_client: httpx.Client | None = None


def remote_backend_enabled(settings: Settings) -> bool:
    return bool(settings.resolved_command_backend_token)


def warm_command_backend(settings: Settings) -> None:
    """Best-effort wake of Render so the first user command is less likely to 502."""
    if not remote_backend_enabled(settings):
        return
    url = f"{settings.resolved_command_backend_url}/api/health"
    try:
        response = _http_client().get(url, timeout=20.0)
        logger.info(
            "Command backend warm-up %s → HTTP %s",
            url,
            response.status_code,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Command backend warm-up failed (non-fatal): %s", exc)


def close_command_backend_client() -> None:
    """Release the shared httpx client (API lifespan shutdown)."""
    global _shared_client
    with _client_lock:
        client = _shared_client
        _shared_client = None
    if client is not None:
        client.close()


def _http_client() -> httpx.Client:
    global _shared_client
    with _client_lock:
        if _shared_client is None or _shared_client.is_closed:
            _shared_client = httpx.Client(
                timeout=httpx.Timeout(45.0, connect=12.0),
                limits=httpx.Limits(
                    max_connections=20,
                    max_keepalive_connections=10,
                ),
                headers={"Accept": "application/json"},
            )
        return _shared_client


def agent_command_name(command_type: CommandType) -> str:
    if command_type == CommandType.OTA:
        return "ota_update"
    return command_type.value


def build_send_command_body(
    device_id: str,
    payload: CommandCreateIn,
    *,
    ota: OtaPackage | None = None,
    process: ProcessTarget | None = None,
    shell: ShellCommand | None = None,
    start_process: StartProcessCommand | None = None,
    free_cpu: FreeCpuCommand | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "device_id": device_id,
        "command": agent_command_name(payload.type),
    }

    if process is not None:
        if process.pid is not None:
            body["pid"] = process.pid
        if process.name:
            body["name"] = process.name
        if payload.type == CommandType.STOP_PROCESS and process.force:
            body["force"] = True
        if (
            payload.type == CommandType.SET_PROCESS_PRIORITY
            and process.priority
        ):
            body["priority"] = process.priority

    if shell is not None:
        body["target"] = shell.target
        if shell.args:
            body["args"] = shell.args

    if start_process is not None:
        body["executable"] = start_process.executable
        if start_process.args:
            body["args"] = start_process.args

    if free_cpu is not None:
        body["threshold"] = free_cpu.threshold
        body["limit"] = free_cpu.limit
        body["action"] = free_cpu.action

    if ota is not None:
        body["version"] = ota.version
        body["url"] = ota.url
        body["sha256"] = ota.sha256

    return body


def _map_status(raw: Any) -> CommandStatus:
    value = str(raw or "").strip().lower()
    if value in _PENDING:
        return CommandStatus.QUEUED
    if value in _DISPATCHED:
        return CommandStatus.SENT
    if value in _TERMINAL_OK:
        return CommandStatus.ACKED
    if value in _TERMINAL_FAIL:
        return CommandStatus.FAILED
    return CommandStatus.QUEUED


def _map_type(raw: Any) -> CommandType:
    value = str(raw or "").strip().lower()
    if value == "ota_update":
        return CommandType.OTA
    try:
        return CommandType(value)
    except ValueError:
        return CommandType.RESTART


def _parse_created_at(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def normalize_remote_command(
    raw: dict[str, Any],
    *,
    fallback_device_id: str,
    fallback_type: CommandType | None = None,
    force_pending: bool = False,
) -> CommandOut:
    ack = raw.get("ack")
    ack_success: bool | None = None
    ack_message: str | None = None
    if isinstance(ack, dict):
        if isinstance(ack.get("success"), bool):
            ack_success = ack["success"]
        msg = ack.get("message")
        if isinstance(msg, str) and msg.strip():
            ack_message = msg.strip()

    note_parts: list[str] = []
    if ack_success is True:
        note_parts.append("ACK: success")
    elif ack_success is False:
        note_parts.append("ACK: failed")
    if ack_message:
        note_parts.append(ack_message)
    elif isinstance(raw.get("message"), str) and raw["message"].strip():
        note_parts.append(raw["message"].strip())
    elif isinstance(raw.get("note"), str) and raw["note"].strip():
        note_parts.append(raw["note"].strip())

    status = _map_status(raw.get("status"))
    # After send-command, treat success as queued even if the payload omitted status.
    if force_pending:
        if status in {CommandStatus.ACKED, CommandStatus.FAILED} and not raw.get(
            "status"
        ):
            status = CommandStatus.QUEUED
        elif status == CommandStatus.ACKED and not isinstance(ack, dict):
            # Bare 200 with no status/ack → still pending for the agent.
            status = CommandStatus.QUEUED
        if status == CommandStatus.QUEUED and not note_parts:
            note_parts.append(
                "Command sent ✓ — Status: Pending (waiting for agent)."
            )

    command_type = (
        _map_type(raw.get("command") or raw.get("type"))
        if (raw.get("command") or raw.get("type"))
        else (fallback_type or CommandType.RESTART)
    )

    return CommandOut(
        id=str(raw.get("command_id") or raw.get("id") or f"cmd-{uuid4().hex[:12]}"),
        deviceId=str(raw.get("device_id") or raw.get("deviceId") or fallback_device_id),
        type=command_type,
        status=status,
        requestedBy=str(raw.get("requested_by") or raw.get("requestedBy") or "portal"),
        createdAt=_parse_created_at(raw.get("created_at") or raw.get("createdAt")),
        note=" — ".join(note_parts) if note_parts else None,
        ackSuccess=ack_success,
        ackMessage=ack_message,
    )


def _unwrap_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("data", "commands", "history", "items", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
    return []


def _unwrap_one(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if isinstance(data, dict):
        return data
    return payload


def _error_detail(payload: Any, text: str, status_code: int) -> str:
    if isinstance(payload, dict):
        detail = payload.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()
        if isinstance(detail, list) and detail:
            # FastAPI validation errors
            first = detail[0]
            if isinstance(first, dict):
                msg = first.get("msg")
                if isinstance(msg, str) and msg.strip():
                    return msg.strip()
        for key in ("error", "message"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    cleaned = (text or "").strip()
    return cleaned[:240] if cleaned else f"HTTP {status_code}"


def _raise_http_error(
    *,
    code: str,
    response: httpx.Response,
    json_body: Any,
    text: str,
) -> None:
    detail = _error_detail(json_body, text, response.status_code)
    if response.status_code in {401, 403}:
        raise AppError(
            "COMMAND_BACKEND_AUTH",
            f"Command backend rejected the admin token ({response.status_code}): "
            f"{detail}. Check WIOT_COMMAND_BACKEND_TOKEN in services/api/.env.",
            status_code=503,
        )
    if response.status_code in _RETRY_STATUS:
        raise AppError(
            code,
            f"Command backend temporarily unavailable ({response.status_code}): "
            f"{detail}. Usually a Render cold start — wait a few seconds and retry.",
            status_code=503,
        )
    raise AppError(
        code,
        f"Command backend request failed ({response.status_code}): {detail}",
        status_code=400,
    )


def _response_has_command_id(parsed: Any, text: str) -> bool:
    """True if the body likely acknowledges a queued command (do not retry POST)."""
    if isinstance(parsed, dict):
        for key in ("command_id", "id"):
            value = parsed.get(key)
            if value is not None and str(value).strip():
                return True
        data = parsed.get("data")
        if isinstance(data, dict):
            for key in ("command_id", "id"):
                value = data.get(key)
                if value is not None and str(value).strip():
                    return True
    lowered = (text or "").lower()
    return "command_id" in lowered and "cmd-" in lowered


def _is_retryable_gateway_response(
    method: str,
    response: httpx.Response,
    parsed: Any,
    text: str,
) -> bool:
    if response.status_code not in _RETRY_STATUS:
        return False
    if method.upper() != "POST":
        return True
    # POST: only retry classic Bad Gateway / cold-start HTML with no command id.
    return not _response_has_command_id(parsed, text)


class CommandBackendProxy:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _headers(self) -> dict[str, str]:
        token = self._settings.resolved_command_backend_token
        if not token:
            raise AppError(
                "COMMAND_BACKEND_MISCONFIGURED",
                "Set WIOT_COMMAND_BACKEND_TOKEN (Render ADMIN_TOKEN) in "
                "services/api/.env — never in the Vite frontend.",
                status_code=503,
            )
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def _base(self) -> str:
        return self._settings.resolved_command_backend_url

    def _request(
        self,
        method: str,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """HTTP with short retries for Render cold-starts / blips."""
        headers = self._headers()
        last_error: Exception | None = None

        for attempt in range(_MAX_ATTEMPTS):
            try:
                response = _http_client().request(
                    method,
                    url,
                    headers=headers,
                    json=json_body,
                )
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                # Never reached the server — safe to retry POST and GET.
                last_error = exc
                logger.warning(
                    "Command backend connect error %s %s (attempt %s/%s): %s",
                    method,
                    url,
                    attempt + 1,
                    _MAX_ATTEMPTS,
                    exc,
                )
            except httpx.TimeoutException as exc:
                last_error = exc
                # POST may have been accepted — do not retry (avoid double-queue).
                if method.upper() == "POST":
                    raise AppError(
                        "COMMAND_DELIVERY_FAILED",
                        "Command backend timed out after the request was sent. "
                        "Check Recent commands before retrying (it may already "
                        f"be queued): {exc}",
                        status_code=504,
                    ) from exc
                logger.warning(
                    "Command backend timeout %s %s (attempt %s/%s)",
                    method,
                    url,
                    attempt + 1,
                    _MAX_ATTEMPTS,
                )
            except httpx.TransportError as exc:
                last_error = exc
                if method.upper() == "POST":
                    raise AppError(
                        "COMMAND_DELIVERY_FAILED",
                        f"Could not reach command backend: {exc}",
                        status_code=502,
                    ) from exc
                logger.warning(
                    "Command backend transport error %s %s (attempt %s/%s): %s",
                    method,
                    url,
                    attempt + 1,
                    _MAX_ATTEMPTS,
                    exc,
                )
            else:
                # Peek body once for POST gateway-blip detection (Render cold start).
                text_preview = response.text
                try:
                    parsed_preview: Any = (
                        response.json() if text_preview else None
                    )
                except ValueError:
                    parsed_preview = None

                if (
                    attempt < _MAX_ATTEMPTS - 1
                    and _is_retryable_gateway_response(
                        method, response, parsed_preview, text_preview
                    )
                ):
                    logger.warning(
                        "Command backend HTTP %s on %s %s — retrying (cold start/blip)",
                        response.status_code,
                        method,
                        url,
                    )
                    time.sleep(
                        _RETRY_BACKOFF_SEC[min(attempt, len(_RETRY_BACKOFF_SEC) - 1)]
                    )
                    continue
                return response

            if attempt < _MAX_ATTEMPTS - 1:
                time.sleep(_RETRY_BACKOFF_SEC[min(attempt, len(_RETRY_BACKOFF_SEC) - 1)])
                continue

        raise AppError(
            "COMMAND_DELIVERY_FAILED",
            f"Could not reach command backend after {_MAX_ATTEMPTS} attempts: "
            f"{last_error}. If Render is waking from sleep, wait ~30s and retry.",
            status_code=503,
        ) from last_error

    def send_command(
        self,
        device_id: str,
        payload: CommandCreateIn,
        *,
        ota: OtaPackage | None = None,
        process: ProcessTarget | None = None,
        shell: ShellCommand | None = None,
        start_process: StartProcessCommand | None = None,
        free_cpu: FreeCpuCommand | None = None,
    ) -> CommandOut:
        body = build_send_command_body(
            device_id,
            payload,
            ota=ota,
            process=process,
            shell=shell,
            start_process=start_process,
            free_cpu=free_cpu,
        )
        url = f"{self._base()}/api/send-command"
        response = self._request("POST", url, json_body=body)

        text = response.text
        try:
            parsed: Any = response.json() if text else None
        except ValueError:
            parsed = None

        if response.status_code >= 400:
            _raise_http_error(
                code="COMMAND_DELIVERY_FAILED",
                response=response,
                json_body=parsed,
                text=text,
            )

        remote = _unwrap_one(parsed)
        if remote:
            return normalize_remote_command(
                remote,
                fallback_device_id=device_id,
                fallback_type=payload.type,
                force_pending=True,
            )

        return CommandOut(
            id=f"cmd-pending-{uuid4().hex[:12]}",
            deviceId=device_id,
            type=payload.type,
            status=CommandStatus.QUEUED,
            requestedBy="portal",
            createdAt=datetime.now(timezone.utc),
            note="Command sent ✓ — Status: Pending (waiting for agent).",
            ackSuccess=None,
            ackMessage=None,
        )

    def list_commands(self, device_id: str) -> list[CommandOut]:
        url = f"{self._base()}/api/commands/{quote(device_id, safe='')}"
        response = self._request("GET", url)

        text = response.text
        try:
            parsed: Any = response.json() if text else None
        except ValueError:
            parsed = None

        if response.status_code >= 400:
            _raise_http_error(
                code="COMMAND_LIST_FAILED",
                response=response,
                json_body=parsed,
                text=text,
            )

        rows = [
            normalize_remote_command(row, fallback_device_id=device_id)
            for row in _unwrap_list(parsed)
            if str(row.get("device_id") or row.get("deviceId") or device_id)
            == device_id
        ]
        rows.sort(key=lambda item: item.created_at, reverse=True)
        return rows
