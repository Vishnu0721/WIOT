"""Pending admin email-change requests — applied only after OTP verify."""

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

logger = logging.getLogger("wiot.api.email_change_pending")

_DOC_TTL_SECONDS = 60 * 60


@dataclass
class PendingEmailChange:
    user_id: str
    current_email: str
    new_email: str
    created_at: float


_lock = threading.Lock()
_memory: dict[str, PendingEmailChange] = {}


def _collection(settings: Settings):
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database]["portal_email_change_requests"]


def upsert_pending(
    *,
    user_id: str,
    current_email: str,
    new_email: str,
    settings: Settings | None = None,
) -> PendingEmailChange:
    cfg = settings or get_settings()
    pending = PendingEmailChange(
        user_id=user_id,
        current_email=current_email.strip().lower(),
        new_email=new_email.strip().lower(),
        created_at=time.time(),
    )
    with _lock:
        _memory[user_id] = pending

    if is_mongo_configured(cfg):
        try:
            _collection(cfg).update_one(
                {"userId": user_id},
                {
                    "$set": {
                        "userId": user_id,
                        "currentEmail": pending.current_email,
                        "newEmail": pending.new_email,
                        "status": "email_pending",
                        "createdAt": pending.created_at,
                    }
                },
                upsert=True,
            )
        except PyMongoError:
            logger.exception("Could not persist email-change pending to Mongo")
    return pending


def get_pending(user_id: str, settings: Settings | None = None) -> PendingEmailChange | None:
    cfg = settings or get_settings()
    now = time.time()

    with _lock:
        mem = _memory.get(user_id)
        if mem is not None:
            if now - mem.created_at > _DOC_TTL_SECONDS:
                _memory.pop(user_id, None)
            else:
                return mem

    if is_mongo_configured(cfg):
        try:
            doc = _collection(cfg).find_one(
                {"userId": user_id, "status": "email_pending"}
            )
        except PyMongoError:
            logger.exception("Could not read email-change pending")
            return None
        if not doc:
            return None
        created = float(doc.get("createdAt") or 0)
        if created and now - created > _DOC_TTL_SECONDS:
            try:
                _collection(cfg).delete_one({"userId": user_id})
            except PyMongoError:
                pass
            return None
        pending = PendingEmailChange(
            user_id=user_id,
            current_email=str(doc.get("currentEmail") or "").strip().lower(),
            new_email=str(doc.get("newEmail") or "").strip().lower(),
            created_at=created or now,
        )
        if not pending.new_email:
            return None
        with _lock:
            _memory[user_id] = pending
        return pending
    return None


def delete_pending(user_id: str, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    with _lock:
        _memory.pop(user_id, None)
    if is_mongo_configured(cfg):
        try:
            _collection(cfg).delete_one({"userId": user_id})
        except PyMongoError:
            logger.exception("Could not delete email-change pending")


def clear_all() -> None:
    with _lock:
        _memory.clear()
