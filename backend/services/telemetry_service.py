"""Business logic for device registry and telemetry storage."""

from datetime import datetime, timezone

from pymongo import ReturnDocument

from backend import database
from backend.models import DeviceRegistration, TelemetryIn


def _now() -> datetime:
    return datetime.now(timezone.utc)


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
    cursor = database.devices().find({}, {"_id": 0}).sort("last_seen", -1)
    return await cursor.to_list(length=500)


async def get_device(device_id: str) -> dict | None:
    return await database.devices().find_one({"device_id": device_id}, {"_id": 0})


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
