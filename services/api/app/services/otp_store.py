"""In-process OTP challenges for email login codes.

Single uvicorn worker is enough for local/portal demos. Codes are hashed;
plaintext is kept only under dry-run for offline smoke.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass


@dataclass
class _Challenge:
    code_hash: str
    expires_at: float
    created_at: float
    attempts: int = 0


_lock = threading.Lock()
_challenges: dict[str, _Challenge] = {}
_dry_run_codes: dict[str, str] = {}


def _hash_code(code: str, *, pepper: str) -> str:
    material = f"{pepper}:{code.strip()}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def hash_code(code: str, *, pepper: str) -> str:
    """Public hash helper for durable register OTP storage."""
    return _hash_code(normalize_code(code) or code.strip(), pepper=pepper)


def codes_match(submitted: str, code_hash: str, *, pepper: str) -> bool:
    candidate = _hash_code(submitted, pepper=pepper)
    return hmac.compare_digest(candidate, code_hash)


def generate_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _key(email: str, purpose: str) -> str:
    return f"{purpose}:{email.strip().lower()}"


def clear_all() -> None:
    """Test helper — wipe store."""
    with _lock:
        _challenges.clear()
        _dry_run_codes.clear()


def peek_dry_run_code(email: str, *, purpose: str = "login") -> str | None:
    key = _key(email, purpose)
    with _lock:
        return _dry_run_codes.get(key)


def revoke(email: str, *, purpose: str = "login") -> None:
    """Drop a pending challenge (e.g. email send failed after issue)."""
    key = _key(email, purpose)
    if not email.strip():
        return
    with _lock:
        _challenges.pop(key, None)
        _dry_run_codes.pop(key, None)


def normalize_code(code: str) -> str:
    """Keep digits only so pasted '123 456' still verifies."""
    return "".join(ch for ch in (code or "").strip() if ch.isdigit())


def issue(
    email: str,
    *,
    code: str,
    ttl_seconds: int,
    pepper: str,
    min_interval_seconds: int,
    dry_run: bool = False,
    purpose: str = "login",
) -> None:
    """Store a new challenge. Raises ValueError if rate-limited."""
    key = _key(email, purpose)
    now = time.time()
    stored_code = normalize_code(code) or code.strip()
    with _lock:
        existing = _challenges.get(key)
        if existing is not None:
            age = now - existing.created_at
            if age < min_interval_seconds and existing.expires_at > now:
                wait = int(min_interval_seconds - age) + 1
                raise ValueError(f"Please wait {wait}s before requesting another code")
        _challenges[key] = _Challenge(
            code_hash=_hash_code(stored_code, pepper=pepper),
            expires_at=now + max(60, ttl_seconds),
            created_at=now,
            attempts=0,
        )
        if dry_run:
            _dry_run_codes[key] = stored_code
        else:
            _dry_run_codes.pop(key, None)


def verify(
    email: str,
    code: str,
    *,
    pepper: str,
    max_attempts: int,
    purpose: str = "login",
) -> bool:
    """Return True and consume challenge on success; False on mismatch/expiry."""
    key = _key(email, purpose)
    submitted = normalize_code(code)
    if not submitted:
        return False
    now = time.time()
    with _lock:
        challenge = _challenges.get(key)
        if challenge is None:
            return False
        if challenge.expires_at <= now:
            _challenges.pop(key, None)
            _dry_run_codes.pop(key, None)
            return False
        if challenge.attempts >= max_attempts:
            _challenges.pop(key, None)
            _dry_run_codes.pop(key, None)
            return False
        challenge.attempts += 1
        expected = challenge.code_hash
        actual = _hash_code(submitted, pepper=pepper)
        if not hmac.compare_digest(expected, actual):
            if challenge.attempts >= max_attempts:
                _challenges.pop(key, None)
                _dry_run_codes.pop(key, None)
            return False
        _challenges.pop(key, None)
        _dry_run_codes.pop(key, None)
        return True
