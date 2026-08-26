"""First-run device enrollment.

Fully automatic: the user never obtains a code, generates a token, or runs a
command. The agent presents the identity it generated for itself and the
backend issues a token unique to that device. The token is written straight
to the OS keystore and is never logged, printed, shown in the UI, or written
to config.json or SQLite.

    device ID exists? ─── no ──▶ generate WIOT-<uuid4>
            │
            ▼
    token in keystore? ─ yes ──▶ start normally
            │ no
            ▼
    POST /api/devices/enroll  (device_id + hostname/platform/version)
            │
            ▼
    token returned once ──▶ secure_store.save_token()

If the local token is lost but the device ID survives, the same call rotates
the token on the existing record instead of creating a second device.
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


async def enroll(server_url: str) -> EnrollmentResult:
    """Obtain this device's own token from the backend.

    Sends only the identity this device generated for itself plus
    descriptive metadata — there is no code or shared secret to present.
    """
    payload = device_identity.get_registration_payload()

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
        # An administrator revoked or disabled this device. Retrying cannot
        # help — the lock is deliberate and survives re-enrollment.
        return EnrollmentResult(False, f"Enrollment refused: {_detail(response)}", permanent=True)
    if response.status_code == 429:
        return EnrollmentResult(False, "Enrollment rate limited by the server; will retry later")
    if response.status_code == 422:
        return EnrollmentResult(False, f"Enrollment rejected: {_detail(response)}", permanent=True)
    if response.status_code == 404:
        # Something answered, but it has no enrollment endpoint — so the URL
        # points at the wrong service, not at a broken one. Almost always
        # either a different app on that port, or a WIOT_SERVER_URL still set
        # to localhost on a machine that is not running the backend. Say the
        # URL out loud: without it there is nothing to go on.
        return EnrollmentResult(
            False,
            f"No wIoT backend at {url} — something answered but has no enrollment "
            f"endpoint. Check WIOT_SERVER_URL in .env points at the backend "
            f"(open {server_url.rstrip('/')}/api/health in a browser to confirm).",
        )
    if response.status_code >= 400:
        return EnrollmentResult(
            False,
            f"Enrollment failed (HTTP {response.status_code}) at {url}: {_detail(response)}",
        )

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

    stored = "encrypted with Windows DPAPI" if secure_store.is_encrypted() else "with owner-only permissions"
    reused = not (body or {}).get("new_device", True)
    event = "Device re-enrolled" if reused else "Device enrolled"
    logger.log("INFO", event, f"Token issued and stored {stored}")
    return EnrollmentResult(True, event)


def _detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(body, dict):
        return str(body.get("detail") or body)[:200]
    return str(body)[:200]
