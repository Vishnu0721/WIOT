"""Pending registration requests (email_pending) — user row created only after OTP verify.

In-process store is enough for single-worker local/dev. When Mongo is configured,
rows are also mirrored to `portal_registration_requests` for durability across reloads.

Register OTP challenges are stored on the pending row (not only in-memory otp_store)
so an API `--reload` does not invalidate a code that was already emailed.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import (
    get_mongo_client,
    is_mongo_configured,
)
from app.schemas import UserRole
from app.services import otp_store

logger = logging.getLogger("wiot.api.registration_pending")

_DOC_TTL_SECONDS = 60 * 60  # abandon stale pending after 1h


@dataclass
class PendingRegistration:
    email: str
    display_name: str
    role: UserRole
    password_hash: str
    created_at: float
    otp_hash: str = ""
    otp_expires_at: float = 0.0
    otp_created_at: float = 0.0
    otp_attempts: int = 0
    dry_run_code: str = ""


_lock = threading.Lock()
_memory: dict[str, PendingRegistration] = {}


def _collection(settings: Settings):
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database]["portal_registration_requests"]


def _persist(pending: PendingRegistration, cfg: Settings) -> None:
    if not is_mongo_configured(cfg):
        return
    try:
        _collection(cfg).update_one(
            {"email": pending.email},
            {
                "$set": {
                    "email": pending.email,
                    "displayName": pending.display_name,
                    "role": pending.role.value,
                    "passwordHash": pending.password_hash,
                    "status": "email_pending",
                    "createdAt": pending.created_at,
                    "otpHash": pending.otp_hash,
                    "otpExpiresAt": pending.otp_expires_at,
                    "otpCreatedAt": pending.otp_created_at,
                    "otpAttempts": pending.otp_attempts,
                    # Never persist plaintext codes to Mongo — dry-run only in memory.
                }
            },
            upsert=True,
        )
    except PyMongoError:
        logger.exception("Could not persist pending registration to Mongo")


def upsert_pending(
    *,
    email: str,
    display_name: str,
    role: UserRole,
    password_hash: str,
    settings: Settings | None = None,
) -> PendingRegistration:
    cfg = settings or get_settings()
    key = email.strip().lower()
    now = time.time()
    with _lock:
        existing = _memory.get(key)
        pending = PendingRegistration(
            email=key,
            display_name=display_name.strip(),
            role=role,
            password_hash=password_hash,
            created_at=now,
            # Keep an existing OTP until issue_otp replaces it (resend / retry).
            otp_hash=existing.otp_hash if existing else "",
            otp_expires_at=existing.otp_expires_at if existing else 0.0,
            otp_created_at=existing.otp_created_at if existing else 0.0,
            otp_attempts=existing.otp_attempts if existing else 0,
            dry_run_code=existing.dry_run_code if existing else "",
        )
        _memory[key] = pending

    _persist(pending, cfg)
    return pending


def get_pending(email: str, settings: Settings | None = None) -> PendingRegistration | None:
    cfg = settings or get_settings()
    key = email.strip().lower()
    now = time.time()

    with _lock:
        mem = _memory.get(key)
        if mem is not None:
            if now - mem.created_at > _DOC_TTL_SECONDS:
                _memory.pop(key, None)
            else:
                return mem

    if is_mongo_configured(cfg):
        try:
            doc = _collection(cfg).find_one({"email": key, "status": "email_pending"})
        except PyMongoError:
            logger.exception("Could not read pending registration")
            return None
        if not doc:
            return None
        created = float(doc.get("createdAt") or 0)
        if created and now - created > _DOC_TTL_SECONDS:
            try:
                _collection(cfg).delete_one({"email": key})
            except PyMongoError:
                pass
            return None
        try:
            role = UserRole(str(doc.get("role") or UserRole.VIEWER.value))
        except ValueError:
            role = UserRole.VIEWER
        pending = PendingRegistration(
            email=key,
            display_name=str(doc.get("displayName") or "").strip() or key.split("@")[0],
            role=role,
            password_hash=str(doc.get("passwordHash") or ""),
            created_at=created or now,
            otp_hash=str(doc.get("otpHash") or ""),
            otp_expires_at=float(doc.get("otpExpiresAt") or 0),
            otp_created_at=float(doc.get("otpCreatedAt") or 0),
            otp_attempts=int(doc.get("otpAttempts") or 0),
            dry_run_code="",
        )
        if not pending.password_hash:
            return None
        with _lock:
            _memory[key] = pending
        return pending
    return None


def issue_otp(
    email: str,
    *,
    code: str,
    ttl_seconds: int,
    pepper: str,
    min_interval_seconds: int,
    dry_run: bool = False,
    settings: Settings | None = None,
) -> None:
    """Attach a new OTP to the pending registration. Raises ValueError if rate-limited."""
    cfg = settings or get_settings()
    key = email.strip().lower()
    now = time.time()
    pending = get_pending(key, settings=cfg)
    if pending is None:
        raise ValueError("No pending registration for that email.")

    with _lock:
        current = _memory.get(key) or pending
        if (
            current.otp_hash
            and current.otp_created_at
            and (now - current.otp_created_at) < min_interval_seconds
            and current.otp_expires_at > now
        ):
            wait = int(min_interval_seconds - (now - current.otp_created_at)) + 1
            raise ValueError(f"Please wait {wait}s before requesting another code")

        current.otp_hash = otp_store.hash_code(code, pepper=pepper)
        current.otp_expires_at = now + max(60, ttl_seconds)
        current.otp_created_at = now
        current.otp_attempts = 0
        current.dry_run_code = code if dry_run else ""
        _memory[key] = current
        snapshot = current

    _persist(snapshot, cfg)

    # Keep in-process otp_store in sync for same-worker verify + dry-run smoke peek.
    otp_store.issue(
        key,
        code=code,
        ttl_seconds=ttl_seconds,
        pepper=pepper,
        min_interval_seconds=0,  # already rate-limited above
        dry_run=dry_run,
        purpose="register",
    )


def verify_otp(
    email: str,
    code: str,
    *,
    pepper: str,
    max_attempts: int,
    settings: Settings | None = None,
) -> bool:
    """Return True and clear OTP on success. False on mismatch / expiry / lockout."""
    cfg = settings or get_settings()
    key = email.strip().lower()
    submitted = otp_store.normalize_code(code)
    if not submitted:
        return False

    # Prefer durable pending challenge (survives API reload); fall back to memory store.
    pending = get_pending(key, settings=cfg)
    now = time.time()
    if pending is not None and pending.otp_hash:
        persist_after: PendingRegistration | None = None
        result = False
        with _lock:
            current = _memory.get(key) or pending
            if now > current.otp_expires_at:
                current.otp_hash = ""
                current.dry_run_code = ""
                _memory[key] = current
                persist_after = current
                result = False
            elif current.otp_attempts >= max_attempts:
                result = False
            elif not otp_store.codes_match(
                submitted, current.otp_hash, pepper=pepper
            ):
                current.otp_attempts += 1
                _memory[key] = current
                persist_after = current
                result = False
            else:
                current.otp_hash = ""
                current.otp_attempts = 0
                current.dry_run_code = ""
                _memory[key] = current
                persist_after = current
                result = True
        if persist_after is not None:
            _persist(persist_after, cfg)
        if result:
            otp_store.revoke(key, purpose="register")
        return result

    return otp_store.verify(
        key,
        submitted,
        pepper=pepper,
        max_attempts=max_attempts,
        purpose="register",
    )


def clear_otp(email: str, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    key = email.strip().lower()
    pending = get_pending(key, settings=cfg)
    if pending is None:
        otp_store.revoke(key, purpose="register")
        return
    with _lock:
        current = _memory.get(key) or pending
        current.otp_hash = ""
        current.otp_expires_at = 0.0
        current.otp_created_at = 0.0
        current.otp_attempts = 0
        current.dry_run_code = ""
        _memory[key] = current
        snapshot = current
    _persist(snapshot, cfg)
    otp_store.revoke(key, purpose="register")


def peek_dry_run_code(email: str) -> str | None:
    """Smoke helper — plaintext only when dry-run issued this process."""
    key = email.strip().lower()
    with _lock:
        mem = _memory.get(key)
        if mem and mem.dry_run_code:
            return mem.dry_run_code
    return otp_store.peek_dry_run_code(key, purpose="register")


def delete_pending(email: str, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    key = email.strip().lower()
    with _lock:
        _memory.pop(key, None)
    otp_store.revoke(key, purpose="register")
    if is_mongo_configured(cfg):
        try:
            _collection(cfg).delete_one({"email": key})
        except PyMongoError:
            logger.exception("Could not delete pending registration")


def clear_all() -> None:
    """Test helper."""
    with _lock:
        _memory.clear()
