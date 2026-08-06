"""MongoDB Atlas access for agent telemetry reads (Phase 2 read path)."""

from __future__ import annotations

import logging
import re
from typing import Any

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import PyMongoError

from app.config import Settings

logger = logging.getLogger("wiot.api.mongo")

_client: MongoClient | None = None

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


def get_mongo_client(settings: Settings) -> MongoClient:
    global _client
    uri = settings.resolved_mongodb_uri
    if not uri:
        raise RuntimeError("MongoDB URI is not configured")
    if _client is None:
        kwargs: dict[str, Any] = {
            "serverSelectionTimeoutMS": 8000,
            "connectTimeoutMS": 8000,
        }
        try:
            import certifi

            kwargs["tlsCAFile"] = certifi.where()
        except ImportError:
            logger.warning("certifi not installed; using system CA bundle for Mongo TLS")
        _client = MongoClient(uri, **kwargs)
        logger.info("MongoDB client created")
    return _client


def get_telemetry_collection(settings: Settings) -> Collection:
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database][settings.resolved_mongodb_collection]


def ping_mongo(settings: Settings) -> bool:
    if not is_mongo_configured(settings):
        return False
    try:
        get_mongo_client(settings).admin.command("ping")
        return True
    except PyMongoError as exc:
        logger.warning("MongoDB ping failed: %s", explain_mongo_error(exc))
        close_mongo_client()
        return False


def close_mongo_client() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None
        logger.info("MongoDB client closed")
