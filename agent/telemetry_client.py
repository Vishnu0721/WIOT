"""HTTP client for talking to the wIoT backend.

This is the agent's only route to persistent storage. The agent has no
database driver and no connection string — it POSTs JSON to the backend,
which owns MongoDB access.

Every failure mode (backend down, DNS failure, timeout, bad token, HTTP
error) is turned into a TelemetryResult rather than an exception, so the
collection loop can log it, surface it in the GUI, and retry on the next
interval instead of dying.
"""

from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

import device_identity

REQUEST_TIMEOUT = 10.0


def validate_server_url(url: str) -> str:
    """Return the normalised backend URL, or raise ValueError explaining why
    it is unusable. Without this a typo is only discovered later, as a stream
    of opaque connection errors on every collection tick."""
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Server URL cannot be empty")
    if any(ch.isspace() for ch in raw):
        raise ValueError("Server URL must not contain spaces")

    candidate = raw if "://" in raw else f"http://{raw}"
    parsed = urlparse(candidate)

    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"scheme must be http or https, got '{parsed.scheme}'")
    try:
        parsed.port
    except ValueError as e:
        raise ValueError(str(e)) from e
    if not parsed.hostname:
        raise ValueError("URL must include a host, e.g. http://localhost:8000")

    return candidate.rstrip("/")


@dataclass
class TelemetryResult:
    ok: bool
    status_code: int | None = None
    message: str = ""

    @property
    def is_auth_failure(self) -> bool:
        return self.status_code in (401, 403)


class TelemetryClient:
    """Async client for the backend's device and telemetry APIs."""

    def __init__(self, server_url: str, device_token: str):
        self.server_url = server_url.rstrip("/")
        self.device_token = device_token

    def update(self, server_url: str, device_token: str) -> None:
        self.server_url = server_url.rstrip("/")
        self.device_token = device_token

    @property
    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.device_token}",
            "Content-Type": "application/json",
        }

    async def _post(self, path: str, payload: dict) -> TelemetryResult:
        url = f"{self.server_url}{path}"
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                response = await client.post(url, json=payload, headers=self._headers)
        except httpx.TimeoutException:
            return TelemetryResult(False, None, f"Request to {url} timed out")
        except httpx.ConnectError:
            return TelemetryResult(False, None, f"Cannot reach backend at {self.server_url}")
        except httpx.HTTPError as e:
            return TelemetryResult(False, None, f"HTTP error contacting {url}: {e}")

        if response.status_code >= 400:
            detail = self._extract_detail(response)
            return TelemetryResult(False, response.status_code, detail)

        return TelemetryResult(True, response.status_code, "ok")

    @staticmethod
    def _extract_detail(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            return response.text[:200] or f"HTTP {response.status_code}"
        if isinstance(body, dict):
            return str(body.get("detail") or body.get("message") or body)[:200]
        return str(body)[:200]

    async def register(self, webhook_url: str = "") -> TelemetryResult:
        """Register this device. The backend treats repeat calls as updates."""
        return await self._post(
            "/api/devices/register", device_identity.get_registration_payload(webhook_url)
        )

    async def send_telemetry(self, payload: dict) -> TelemetryResult:
        return await self._post("/api/telemetry", payload)

    async def health(self) -> TelemetryResult:
        url = f"{self.server_url}/api/health"
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                response = await client.get(url)
        except httpx.HTTPError as e:
            return TelemetryResult(False, None, str(e))
        return TelemetryResult(response.status_code < 400, response.status_code, response.text[:200])
