"""First-run device enrollment.

The end user never generates a token by hand. On first run the agent proves
it is allowed to join the fleet with a one-time enrollment code, and the
backend issues a token unique to this device. The token is written straight
to the OS keystore and is never logged, printed, shown in the UI, or written
to config.json or SQLite.

    device ID exists? ─── no ──▶ generate WIOT-<uuid4>
            │
            ▼
    token in keystore? ─ yes ──▶ start normally
            │ no
            ▼
    POST /api/devices/enroll  (device_id + enrollment code)
            │
            ▼
    token returned once ──▶ secure_store.save_token()
"""

from dataclasses import dataclass

import httpx

import config
import device_identity
import secure_store
from logger import get_logger

logger = get_logger()

ENROLL_TIMEOUT = 20.0


@dataclass
class EnrollmentResult:
    ok: bool
    message: str = ""
    # True when retrying cannot help (bad or used code, rejected device id).
    permanent: bool = False


def is_enrolled() -> bool:
    """A device is enrolled once it holds a usable token."""
    return not config.validate_device_token(config.get_device_token())


async def enroll(server_url: str, enrollment_code: str, webhook_url: str = "") -> EnrollmentResult:
    """Exchange an enrollment code for this device's own token."""
    code = (enrollment_code or "").strip()
    if not code:
        return EnrollmentResult(
            False,
            "No enrollment code configured. Set WIOT_ENROLLMENT_CODE in .env "
            "or enter the code in Settings.",
            permanent=True,
        )

    payload = device_identity.get_registration_payload(webhook_url)
    payload["enrollment_code"] = code

    url = f"{server_url.rstrip('/')}/api/devices/enroll"
    logger.log("INFO", "Enrolling device", device_identity.get_device_id())

    try:
        async with httpx.AsyncClient(timeout=ENROLL_TIMEOUT) as client:
            response = await client.post(url, json=payload)
    except httpx.TimeoutException:
        return EnrollmentResult(False, f"Enrollment request to {url} timed out")
    except httpx.ConnectError as e:
        reason = "name resolution failed" if "getaddrinfo" in str(e).lower() else "connection refused"
        return EnrollmentResult(False, f"Cannot reach backend at {server_url} ({reason})")
    except httpx.HTTPError as e:
        return EnrollmentResult(False, f"Enrollment failed: {e}")

    if response.status_code == 403:
        return EnrollmentResult(False, f"Enrollment refused: {_detail(response)}", permanent=True)
    if response.status_code == 422:
        return EnrollmentResult(False, f"Enrollment rejected: {_detail(response)}", permanent=True)
    if response.status_code >= 400:
        return EnrollmentResult(False, f"Enrollment failed (HTTP {response.status_code}): {_detail(response)}")

    try:
        body = response.json()
    except ValueError:
        return EnrollmentResult(False, "Backend returned a non-JSON enrollment response")

    token = (body or {}).get("device_token", "")
    problem = config.validate_device_token(token)
    if problem:
        # Never echo the value itself, even when it is malformed.
        return EnrollmentResult(False, f"Backend returned an unusable token ({problem})")

    try:
        secure_store.save_token(token)
    except OSError as e:
        return EnrollmentResult(False, f"Could not store the device token securely: {e}")

    # Single-use: keeping it around would leave a spent secret on disk.
    config.clear_enrollment_code()

    stored = "encrypted with Windows DPAPI" if secure_store.is_encrypted() else "with owner-only permissions"
    logger.log("INFO", "Device enrolled", f"Token issued and stored {stored}")
    return EnrollmentResult(True, "Device enrolled")


def _detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(body, dict):
        return str(body.get("detail") or body)[:200]
    return str(body)[:200]
