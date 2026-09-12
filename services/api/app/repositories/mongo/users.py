"""Mongo-backed portal users (`portal_users`).

Seed demo admin/viewer once when the collection is empty — never overwrite
existing rows (passwords and custom users stay durable across API restarts).
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.interfaces import IUserRepository, UserRecord
from app.repositories.mongo.client import get_portal_users_collection
from app.schemas import UserOut, UserRole
from app.security.passwords import hash_password, verify_password

logger = logging.getLogger("wiot.api.mongo.users")

_indexes_ready = False
_seed_lock = threading.Lock()
_seeded_for: set[str] = set()


def _ensure_indexes(settings: Settings) -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    collection = get_portal_users_collection(settings)
    try:
        collection.create_index([("id", ASCENDING)], unique=True)
        collection.create_index([("email", ASCENDING)], unique=True)
        # At most one portal admin (multi-worker safe with the register lock).
        collection.create_index(
            [("role", ASCENDING)],
            unique=True,
            partialFilterExpression={"role": UserRole.ADMIN.value},
            name="unique_single_admin",
        )
        _indexes_ready = True
    except PyMongoError as exc:
        logger.warning("Could not ensure portal_users indexes: %s", exc)


def _doc_to_record(doc: dict[str, Any]) -> UserRecord:
    payload = {k: v for k, v in doc.items() if k != "_id"}
    if "id" not in payload and doc.get("_id") is not None:
        payload["id"] = str(doc["_id"])
    return UserRecord.model_validate(payload)


# Demo emails only. Real users keep whatever displayName is stored on their row.
_DEMO_PLACEHOLDER_NAMES: tuple[tuple[str, str, str], ...] = (
    ("admin@wiot.app", "Alex Admin", "Vishnu"),
    ("viewer@wiot.app", "Vera Viewer", "Ram"),
)

# One-time migrate only while the account still uses the old shared demo password.
_DEMO_PASSWORD_MIGRATIONS: tuple[tuple[str, str, str], ...] = (
    ("admin@wiot.app", "wiot-demo", "Admin@1233"),
    ("viewer@wiot.app", "wiot-demo", "Viewer@123"),
)

_DEMO_PASSWORDS: dict[str, str] = {
    "admin@wiot.app": "Admin@1233",
    "viewer@wiot.app": "Viewer@123",
}


def _align_demo_placeholder_names(collection: Any) -> None:
    """Rename leftover demo placeholders only — never other emails or custom names."""
    for email, old_name, new_name in _DEMO_PLACEHOLDER_NAMES:
        try:
            result = collection.update_one(
                {"email": email, "displayName": old_name},
                {"$set": {"displayName": new_name}},
            )
            if result.modified_count:
                logger.info("Updated demo display name for %s", email)
        except PyMongoError:
            logger.warning(
                "Could not align demo display name for %s", email, exc_info=True
            )


def _align_demo_passwords(collection: Any) -> None:
    """Upgrade demo accounts still on wiot-demo; skip if client already changed them."""
    for email, old_password, new_password in _DEMO_PASSWORD_MIGRATIONS:
        try:
            doc = collection.find_one({"email": email})
            if doc is None:
                doc = collection.find_one(
                    {"email": {"$regex": f"^{email}$", "$options": "i"}}
                )
            if doc is None:
                continue
            current_hash = str(
                doc.get("passwordHash") or doc.get("password_hash") or ""
            )
            if not current_hash:
                continue
            if not verify_password(old_password, current_hash):
                continue
            result = collection.update_one(
                {"_id": doc["_id"]},
                {"$set": {"passwordHash": hash_password(new_password)}},
            )
            if result.modified_count:
                logger.info("Migrated demo password for %s", email)
        except PyMongoError:
            logger.warning(
                "Could not migrate demo password for %s", email, exc_info=True
            )
        except Exception:
            # verify_password can raise on corrupt hashes — leave the row alone.
            logger.warning(
                "Could not verify demo password for %s", email, exc_info=True
            )


def _demo_users() -> list[UserRecord]:
    return [
        UserRecord(
            id="user-admin",
            email="admin@wiot.app",
            displayName="Vishnu",
            role=UserRole.ADMIN,
            createdAt=datetime(2026, 1, 10, 9, 0, tzinfo=timezone.utc),
            passwordHash=hash_password(_DEMO_PASSWORDS["admin@wiot.app"]),
        ),
        UserRecord(
            id="user-viewer",
            email="viewer@wiot.app",
            displayName="Ram",
            role=UserRole.VIEWER,
            createdAt=datetime(2026, 2, 14, 11, 30, tzinfo=timezone.utc),
            passwordHash=hash_password(_DEMO_PASSWORDS["viewer@wiot.app"]),
        ),
    ]


class MongoUserRepository(IUserRepository):
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        _ensure_indexes(self._settings)
        self._ensure_demo_seed()

    def _collection_key(self) -> str:
        return (
            f"{self._settings.resolved_mongodb_database}:"
            f"{self._settings.resolved_mongodb_portal_users_collection}"
        )

    def _ensure_demo_seed(self) -> None:
        """Insert demo users only when portal_users is empty."""
        key = self._collection_key()
        if key in _seeded_for:
            return
        with _seed_lock:
            if key in _seeded_for:
                return
            collection = get_portal_users_collection(self._settings)
            try:
                count = collection.count_documents({})
            except PyMongoError:
                logger.exception("Could not count portal_users for seed")
                raise
            if count == 0:
                for user in _demo_users():
                    self.upsert(user)
                logger.info(
                    "Seeded demo portal_users (admin@wiot.app / viewer@wiot.app)"
                )
            else:
                _align_demo_placeholder_names(collection)
                _align_demo_passwords(collection)
            _seeded_for.add(key)

    def list_users(self) -> list[UserOut]:
        collection = get_portal_users_collection(self._settings)
        try:
            docs = list(collection.find({}).sort("email", ASCENDING))
        except PyMongoError:
            logger.exception("Mongo list_users failed")
            raise
        return [
            UserOut.model_validate(record.model_dump(by_alias=True))
            for record in (_doc_to_record(doc) for doc in docs)
        ]

    def get_by_email(self, email: str) -> UserRecord | None:
        collection = get_portal_users_collection(self._settings)
        needle = email.strip().lower()
        try:
            doc = collection.find_one({"email": needle})
            if doc is None:
                # Case-insensitive fallback for older/manual rows.
                doc = collection.find_one(
                    {"email": {"$regex": f"^{needle}$", "$options": "i"}}
                )
        except PyMongoError:
            logger.exception("Mongo get_by_email failed")
            raise
        if doc is None:
            return None
        return _doc_to_record(doc)

    def get_by_id(self, user_id: str) -> UserOut | None:
        collection = get_portal_users_collection(self._settings)
        try:
            doc = collection.find_one({"id": user_id})
        except PyMongoError:
            logger.exception("Mongo get_by_id failed")
            raise
        if doc is None:
            return None
        record = _doc_to_record(doc)
        return UserOut.model_validate(record.model_dump(by_alias=True))

    def get_record_by_id(self, user_id: str) -> UserRecord | None:
        collection = get_portal_users_collection(self._settings)
        try:
            doc = collection.find_one({"id": user_id})
        except PyMongoError:
            logger.exception("Mongo get_record_by_id failed")
            raise
        if doc is None:
            return None
        return _doc_to_record(doc)

    def count_admins(self) -> int:
        collection = get_portal_users_collection(self._settings)
        try:
            return int(collection.count_documents({"role": UserRole.ADMIN.value}))
        except PyMongoError:
            logger.exception("Mongo count_admins failed")
            raise

    def upsert(self, user: UserRecord) -> UserRecord:
        collection = get_portal_users_collection(self._settings)
        payload = user.model_dump(by_alias=True, mode="json")
        # Normalize email storage to lowercase for stable login lookups.
        payload["email"] = str(payload.get("email") or user.email).strip().lower()
        try:
            collection.replace_one({"id": user.id}, payload, upsert=True)
        except PyMongoError:
            logger.exception("Mongo upsert user failed")
            raise
        return user

    def delete(self, user_id: str) -> bool:
        collection = get_portal_users_collection(self._settings)
        try:
            result = collection.delete_one({"id": user_id})
        except PyMongoError:
            logger.exception("Mongo delete user failed")
            raise
        return int(result.deleted_count or 0) > 0
