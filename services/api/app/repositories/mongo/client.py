"""MongoDB Atlas access for agent telemetry reads (Phase 2 read path)."""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import OperationFailure, PyMongoError

from app.config import Settings

logger = logging.getLogger("wiot.api.mongo")

_client: MongoClient | None = None
_client_lock = threading.Lock()

# IndexOptionsConflict (85) / IndexKeySpecsConflict (86): same name, different options.
# Treat as success when Atlas already has a usable index (e.g. unique device_id).
_INDEX_ALREADY_OK = {85, 86}


def ensure_index(collection: Collection, keys: list[tuple[str, int]], **kwargs: Any) -> None:
    """Create an index; ignore conflicts when an equivalent index already exists."""
    try:
        collection.create_index(keys, **kwargs)
    except OperationFailure as exc:
        if exc.code in _INDEX_ALREADY_OK:
            logger.info("Leaving existing Mongo index in place for %s", keys)
            return
        raise

_IP_HINT = (
    "MongoDB Atlas blocked this connection (often Network Access / IP allowlist). "
    "In Atlas → Network Access → Add IP Address → Add Current IP Address "
    "(or temporarily 0.0.0.0/0 for testing), wait until Active, then retry. "
    "Browsing collections in the Atlas website can work even when this PC's driver is blocked."
)


def is_mongo_configured(settings: Settings) -> bool:
    return bool(settings.resolved_mongodb_uri)


def explain_mongo_error(exc: BaseException) -> str:
    """Turn driver errors into an actionable message for the portal."""
    text = str(exc)
    lowered = text.lower()
    if "cannot use mongoclient after close" in lowered:
        return (
            "MongoDB client was reset mid-request. Restart the API and try again. "
            "If this persists, check Atlas Network Access for your current IP."
        )
    if (
        "tlsv1_alert_internal_error" in lowered
        or "ssl handshake failed" in lowered
        or "tlsv1 alert internal error" in lowered
    ):
        return _IP_HINT
    if "authentication failed" in lowered or "bad auth" in lowered:
        return (
            "MongoDB authentication failed. Check MONGODB_URI user/password "
            "(URL-encode special characters in the password)."
        )
    if "ServerSelectionTimeoutError" in type(exc).__name__ or "timed out" in lowered:
        short = re.sub(r"\s+", " ", text)
        if len(short) > 180:
            short = short[:177] + "..."
        if "ssl" in lowered or "tls" in lowered:
            return f"{_IP_HINT} Details: {short}"
        return f"Could not reach MongoDB Atlas. Details: {short}"
    short = re.sub(r"\s+", " ", text)
    if len(short) > 220:
        short = short[:217] + "..."
    return short


def _build_client(uri: str) -> MongoClient:
    kwargs: dict[str, Any] = {
        "serverSelectionTimeoutMS": 8000,
        "connectTimeoutMS": 8000,
    }
    try:
        import certifi

        kwargs["tlsCAFile"] = certifi.where()
    except ImportError:
        logger.warning("certifi not installed; using system CA bundle for Mongo TLS")
    return MongoClient(uri, **kwargs)


def get_mongo_client(settings: Settings) -> MongoClient:
    """Return a process-wide Mongo client. Do not close it on request errors."""
    global _client
    uri = settings.resolved_mongodb_uri
    if not uri:
        raise RuntimeError("MongoDB URI is not configured")

    with _client_lock:
        if _client is None:
            _client = _build_client(uri)
            logger.info("MongoDB client created")
        return _client


def get_telemetry_collection(settings: Settings) -> Collection:
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database][settings.resolved_mongodb_collection]


def get_alerts_collection(settings: Settings) -> Collection:
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database][
        settings.resolved_mongodb_alerts_collection
    ]


def get_cep_rules_collection(settings: Settings) -> Collection:
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database][
        settings.resolved_mongodb_cep_rules_collection
    ]


def get_cep_streaks_collection(settings: Settings) -> Collection:
    """Durable consecutive-eval counters for the alert evaluator."""
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database][
        settings.resolved_mongodb_cep_streaks_collection
    ]


def get_devices_collection(settings: Settings) -> Collection:
    """OS-agent device registry (webhook_url per device_id)."""
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database][
        settings.resolved_mongodb_devices_collection
    ]


def get_portal_commands_collection(settings: Settings) -> Collection:
    """Portal command history (Option A — isolated from osagent `commands`)."""
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database][
        settings.resolved_mongodb_portal_commands_collection
    ]


def get_portal_users_collection(settings: Settings) -> Collection:
    """Portal durable users (demo seed once when empty)."""
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database][
        settings.resolved_mongodb_portal_users_collection
    ]


def get_portal_device_aliases_collection(settings: Settings) -> Collection:
    """Portal display names for fleet devices (stable id → label)."""
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database][
        settings.resolved_mongodb_portal_device_aliases_collection
    ]


def ping_mongo(settings: Settings, *, timeout_ms: int = 8000) -> bool:
    """Best-effort reachability check. Use a short timeout_ms for /health."""
    if not is_mongo_configured(settings):
        return False
    uri = settings.resolved_mongodb_uri
    try:
        # Dedicated short-lived client so health never waits on the shared
        # client's 8s Atlas selection while the allowlist is wrong.
        kwargs: dict[str, Any] = {
            "serverSelectionTimeoutMS": max(200, int(timeout_ms)),
            "connectTimeoutMS": max(200, int(timeout_ms)),
        }
        try:
            import certifi

            kwargs["tlsCAFile"] = certifi.where()
        except ImportError:
            pass
        client = MongoClient(uri, **kwargs)
        try:
            client.admin.command("ping")
            return True
        finally:
            client.close()
    except PyMongoError as exc:
        logger.warning("MongoDB ping failed: %s", explain_mongo_error(exc))
        return False


def close_mongo_client() -> None:
    """Close only on API shutdown (lifespan), never on per-request failures."""
    global _client
    with _client_lock:
        if _client is not None:
            _client.close()
            _client = None
            logger.info("MongoDB client closed")
