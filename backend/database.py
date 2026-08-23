"""MongoDB access. This is the ONLY place in the project that holds a
database connection string — the OS Agent reaches storage exclusively
through this backend's HTTP API.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

MONGODB_URI = os.getenv("MONGODB_URI", "")
DATABASE_NAME = os.getenv("DATABASE_NAME", "wiot")
TELEMETRY_COLLECTION = os.getenv("TELEMETRY_COLLECTION", "telemetry")
DEVICES_COLLECTION = os.getenv("DEVICES_COLLECTION", "devices")
COMMANDS_COLLECTION = os.getenv("COMMANDS_COLLECTION", "commands")
# The queue the Unified Web Platform writes into: wiot.portal_commands.
# Distinct from COMMANDS_COLLECTION, which is this backend's own audit log of
# what it dispatched: one is the inbox, the other is the record.
PORTAL_COMMANDS_COLLECTION = os.getenv("PORTAL_COMMANDS_COLLECTION", "portal_commands")

_client: AsyncIOMotorClient | None = None


def describe_target() -> str:
    """Human-readable connection target with credentials stripped.

    Logged at startup so it is never ambiguous which database the running
    process is actually using — a stale process still holding a previous
    .env otherwise looks identical to a correctly configured one.
    """
    uri = MONGODB_URI
    if not uri:
        return "<unset>"
    scheme, _, rest = uri.partition("://")
    if "@" in rest:
        rest = rest.split("@", 1)[1]
    host = rest.split("/", 1)[0]
    return f"{scheme}://{host}/{DATABASE_NAME}"


def connect() -> AsyncIOMotorClient:
    global _client
    if not MONGODB_URI:
        raise RuntimeError("MONGODB_URI is not set in backend/.env")
    if _client is None:
        _client = AsyncIOMotorClient(MONGODB_URI, serverSelectionTimeoutMS=5000)
    return _client


def close() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


def get_db():
    return connect()[DATABASE_NAME]


def devices():
    return get_db()[DEVICES_COLLECTION]


def telemetry():
    return get_db()[TELEMETRY_COLLECTION]


def commands():
    return get_db()[COMMANDS_COLLECTION]


def portal_commands():
    """wiot.portal_commands — the pending-command queue the watcher reads."""
    return get_db()[PORTAL_COMMANDS_COLLECTION]



async def ping() -> bool:
    """True when the database answers. Never raises — callers use it to
    report health rather than to crash."""
    try:
        await connect().admin.command("ping")
        return True
    except Exception as e:  # noqa: BLE001 - surfaced to the caller as health status
        ping.last_error = str(e)
        return False


ping.last_error = ""


async def ensure_indexes() -> None:
    """device_id is the fleet-wide primary key; a unique index is what makes
    registration idempotent even under concurrent registrations."""
    await devices().create_index("device_id", unique=True)
    # Device authentication is a lookup by token hash on every request.
    await devices().create_index("token_hash", sparse=True)
    await telemetry().create_index([("device_id", 1), ("timestamp", -1)])
    await commands().create_index([("device_id", 1), ("created_at", -1)])
    # The watcher's polling query is exactly this: pending commands, oldest
    # first. Without the index it degrades into a collection scan on every
    # poll, which at a one-second interval is the difference between a cheap
    # background task and a permanent load on the cluster.
    await portal_commands().create_index([("status", 1), ("createdAt", 1)])
    await portal_commands().create_index([("deviceId", 1), ("status", 1)])
    # `id` is the platform's own identifier, distinct from Mongo's _id.
    # Unique+sparse so a re-submitted command cannot silently become two.
    await portal_commands().create_index("id", unique=True, sparse=True)
