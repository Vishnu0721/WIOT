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
ENROLLMENT_CODES_COLLECTION = os.getenv("ENROLLMENT_CODES_COLLECTION", "enrollment_codes")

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


def enrollment_codes():
    return get_db()[ENROLLMENT_CODES_COLLECTION]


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
    await enrollment_codes().create_index("code_hash", unique=True)
