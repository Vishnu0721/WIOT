"""MongoDB access. This is the ONLY place in the project that holds a
database connection string — the OS Agent reaches storage exclusively
through this backend's HTTP API.
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger("wiot.backend")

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


# Fields the current portal_commands schema actually uses. Any index built on
# something else is a leftover from an earlier shape.
_PORTAL_COMMAND_FIELDS = {"_id", "device_id", "status", "created_at", "dispatched_at"}


async def _drop_stale_command_indexes() -> None:
    """Remove indexes built for a field the schema no longer has.

    Dropping a `create_index` call does not drop the index it created — that
    lives in the database. The old schema carried its identifier in an `id`
    field with a unique index on it. New documents have no `id`, so Mongo
    reads every one of them as `id: null` and the unique index rejects the
    second command ever queued, as a duplicate-key error that looks nothing
    like a schema-migration problem.

    So an upgrading deployment must actively clean up after itself. Only
    indexes whose keys reference an unknown field are touched; `_id_` and
    anything matching the current schema are left alone.
    """
    try:
        existing = await portal_commands().index_information()
    except Exception as e:  # noqa: BLE001 - a fresh database has no indexes yet
        logger.debug("Could not read portal_commands indexes: %s", e)
        return

    for name, spec in existing.items():
        if name == "_id_":
            continue
        fields = {field for field, _direction in spec.get("key", [])}
        stale = fields - _PORTAL_COMMAND_FIELDS
        if not stale:
            continue
        try:
            await portal_commands().drop_index(name)
            logger.warning("Dropped stale index %s on portal_commands (fields: %s)",
                           name, ", ".join(sorted(stale)))
        except Exception as e:  # noqa: BLE001 - never block startup on cleanup
            logger.warning("Could not drop stale index %s: %s", name, e)


async def ensure_indexes() -> None:
    """device_id is the fleet-wide primary key; a unique index is what makes
    registration idempotent even under concurrent registrations."""
    await devices().create_index("device_id", unique=True)
    # Device authentication is a lookup by token hash on every request.
    await devices().create_index("token_hash", sparse=True)
    await telemetry().create_index([("device_id", 1), ("timestamp", -1)])
    await commands().create_index([("device_id", 1), ("created_at", -1)])

    # Before adding ours, clear out any index built for a schema we no longer
    # write. See _drop_stale_command_indexes().
    await _drop_stale_command_indexes()

    await portal_commands().create_index([("status", 1), ("created_at", 1)])
    # Exactly the get-command query: this device's pending commands, oldest
    # first. Every agent runs it every 3s, so it must never scan.
    await portal_commands().create_index(
        [("device_id", 1), ("status", 1), ("created_at", 1)])
    # The recovery sweep: dispatched claims older than the timeout.
    await portal_commands().create_index([("status", 1), ("dispatched_at", 1)])
