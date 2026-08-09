"""Device authentication.

Agents present a shared device token as `Authorization: Bearer <token>`.
Tokens are read from backend/.env only — never hardcoded here.
"""

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Header, HTTPException, status

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _load_tokens() -> set[str]:
    raw = os.getenv("DEVICE_TOKENS", "")
    return {token.strip() for token in raw.split(",") if token.strip()}


DEVICE_TOKENS = _load_tokens()


def _extract_bearer(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header must be 'Bearer <token>'",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token.strip()


async def require_device_token(authorization: str | None = Header(default=None)) -> str:
    """FastAPI dependency: validate the caller's device token.

    Comparison is constant-time so a wrong token cannot be recovered by
    timing the response.
    """
    token = _extract_bearer(authorization)

    if not DEVICE_TOKENS:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No DEVICE_TOKENS configured on the server",
        )

    for known in DEVICE_TOKENS:
        if secrets.compare_digest(token, known):
            return token

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid device token",
        headers={"WWW-Authenticate": "Bearer"},
    )
