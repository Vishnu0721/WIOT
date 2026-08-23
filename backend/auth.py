"""Authentication.

Two kinds of caller:

* **Devices** present a per-device token issued at enrollment. Only the
  SHA-256 hash of that token is stored, so a database dump cannot be replayed
  against the API. Lookup is by hash, which both authenticates the caller and
  identifies which device it is.
* **Administrators** present ADMIN_TOKEN (backend/.env) to manage devices:
  listing them, and revoking, disabling or reactivating one.

Plain SHA-256 is the right primitive here: these are 256-bit values from
`secrets.token_urlsafe(32)`, not user-chosen passwords, so there is no
dictionary to attack and a slow KDF would only add latency to every request.
"""

import hashlib
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Header, HTTPException, status

from backend import database

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")


def hash_token(token: str) -> str:
    """Stable hash used for both storage and lookup."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def _extract_bearer(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header must be 'Bearer <token>'",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token.strip()


async def require_device(authorization: str | None = Header(default=None)) -> dict:
    """FastAPI dependency: authenticate a device and return its record.

    Returns the device document so routes can compare the authenticated
    identity against the device_id in the request body — one device must not
    be able to write telemetry or receive commands as another.
    """
    token = _extract_bearer(authorization)

    try:
        device = await database.devices().find_one({"token_hash": hash_token(token)})
    except Exception as e:  # noqa: BLE001 - DB outage must not read as "bad token"
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {e}",
        ) from e

    if device is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid device token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # "revoked" and "disabled" both deny access; the distinction is intent,
    # recorded for the operator, not a difference in enforcement.
    state = device.get("token_status", "active")
    if state != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"This device has been {state}",
        )

    return device


async def authenticate_device_token(token: str) -> dict:
    """Same check as require_device, without the HTTP dependency machinery.

    A WebSocket handshake cannot raise HTTPException usefully — there is no
    response body to put a detail in — so the socket route needs the lookup
    on its own and closes with a status code instead. Sharing this function
    keeps the two paths from drifting apart.

    Raises PermissionError with a human-readable reason; lets database
    failures propagate, because "the database is down" must never be
    reported to a device as "your token is bad".
    """
    device = await database.devices().find_one({"token_hash": hash_token(token)})
    if device is None:
        raise PermissionError("Invalid device token")

    state = device.get("token_status", "active")
    if state != "active":
        raise PermissionError(f"This device has been {state}")
    return device


async def require_admin(authorization: str | None = Header(default=None)) -> str:
    """FastAPI dependency for operator-only endpoints (device management,
    telemetry queries, command dispatch)."""
    token = _extract_bearer(authorization)

    if not ADMIN_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No ADMIN_TOKEN configured on the server",
        )
    if not secrets.compare_digest(token, ADMIN_TOKEN):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token
