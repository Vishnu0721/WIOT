"""Business logic for device registry, enrollment and telemetry storage."""

import logging
import uuid
from datetime import datetime, timezone

from pymongo import ReturnDocument

from backend import auth, database
from backend.models import DeviceRegistration, TelemetryIn

logger = logging.getLogger("wiot.backend")

# Device lifecycle states. Only "active" may authenticate; the other two are
# administrative locks that survive re-enrollment.
STATE_ACTIVE = "active"
STATE_REVOKED = "revoked"
STATE_DISABLED = "disabled"
BLOCKED_STATES = (STATE_REVOKED, STATE_DISABLED)


class EnrollmentBlocked(Exception):
    """A device exists but its administrator has locked it out."""

    def __init__(self, state: str):
        self.state = state
        super().__init__(f"This device has been {state}")


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def enroll_device(registration: DeviceRegistration) -> tuple[dict, str, bool]:
    """Register a device and issue it a unique token.

    Enrollment is self-service: a device presents the ID it generated for
    itself and receives a token that belongs only to it. Returns
    (device document, plaintext token, is_new). The plaintext is returned to
    the caller exactly once and is never stored — only its hash is.

    Re-enrollment (same device_id, e.g. the local token file was lost) keeps
    the existing record and rotates its token rather than creating a second
    device, so restarts and recoveries never fan out into duplicates.

    A revoked or disabled device is refused: if an administrator's revocation
    could be undone by simply enrolling again, revocation would mean nothing.
    """
    existing = await database.devices().find_one({"device_id": registration.device_id})
    if existing is not None:
        state = existing.get("token_status", STATE_ACTIVE)
        if state in BLOCKED_STATES:
            raise EnrollmentBlocked(state)

    token = auth.new_token()
    now = _now()
    is_new = existing is None

    document = await database.devices().find_one_and_update(
        {"device_id": registration.device_id},
        {
            "$set": {
                "hostname": registration.hostname,
                "platform": registration.platform,
                "agent_version": registration.agent_version,
                "webhook_url": registration.webhook_url,
                "token_hash": auth.hash_token(token),
                "token_status": STATE_ACTIVE,
                "token_issued_at": now,
                "last_seen": now,
                "status": "online",
            },
            "$setOnInsert": {"device_id": registration.device_id, "registered_at": now},
            "$inc": {"enrollment_count": 1},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    # Security-relevant either way, and never includes the token itself.
    if is_new:
        logger.info("Device enrolled: %s (%s)", registration.device_id, registration.platform)
    else:
        logger.warning(
            "Device re-enrolled, token rotated: %s (enrollment #%s)",
            registration.device_id,
            document.get("enrollment_count"),
        )

    document.pop("_id", None)
    document.pop("token_hash", None)
    return document, token, is_new


async def set_device_token_status(device_id: str, status_value: str) -> bool:
    result = await database.devices().update_one(
        {"device_id": device_id}, {"$set": {"token_status": status_value}}
    )
    return result.matched_count > 0


async def register_device(registration: DeviceRegistration) -> dict:
    """Idempotent upsert keyed on device_id.

    Re-registering the same device updates its metadata and last_seen but
    never creates a second record — the unique index on device_id backs
    this up at the storage layer.
    """
    now = _now()
    document = await database.devices().find_one_and_update(
        {"device_id": registration.device_id},
        {
            "$set": {
                "hostname": registration.hostname,
                "platform": registration.platform,
                "agent_version": registration.agent_version,
                "webhook_url": registration.webhook_url,
                "last_seen": now,
                "status": "online",
            },
            "$setOnInsert": {"device_id": registration.device_id, "registered_at": now},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    document.pop("_id", None)
    return document


async def store_telemetry(payload: TelemetryIn) -> str:
    """Persist one telemetry document and refresh the device's last_seen.

    Fields for disabled metrics are excluded entirely (not stored as null),
    so a document faithfully records which metrics were enabled at capture.
    """
    document = payload.model_dump(exclude_none=True)
    document["received_at"] = _now()

    result = await database.telemetry().insert_one(document)

    await database.devices().update_one(
        {"device_id": payload.device_id},
        {
            "$set": {"last_seen": _now(), "status": "online"},
            "$setOnInsert": {"device_id": payload.device_id, "registered_at": _now()},
        },
        upsert=True,
    )
    return str(result.inserted_id)


async def list_devices() -> list[dict]:
    # token_hash is excluded: it never needs to leave the database.
    cursor = database.devices().find({}, {"_id": 0, "token_hash": 0}).sort("last_seen", -1)
    return await cursor.to_list(length=500)


async def get_device(device_id: str) -> dict | None:
    return await database.devices().find_one({"device_id": device_id}, {"_id": 0, "token_hash": 0})


async def get_telemetry(device_id: str, limit: int = 50) -> list[dict]:
    cursor = (
        database.telemetry()
        .find({"device_id": device_id}, {"_id": 0})
        .sort("received_at", -1)
        .limit(limit)
    )
    documents = await cursor.to_list(length=limit)
    for document in documents:
        received = document.get("received_at")
        if isinstance(received, datetime):
            document["received_at"] = received.isoformat()
    return documents


async def record_command(device_id: str, command: dict, delivered: bool, response: str) -> None:
    await database.commands().insert_one(
        {
            "device_id": device_id,
            "command": command,
            "delivered": delivered,
            "response": response,
            "created_at": _now(),
        }
    )


def utcnow() -> datetime:
    """Timezone-aware now, for callers outside this module."""
    return _now()


def new_command_id() -> str:
    """Identifier for a command the platform did not supply one for.

    A UUID rather than a counter: command IDs are generated by several
    processes at once and must not collide.
    """
    return f"CMD-{uuid.uuid4()}"
