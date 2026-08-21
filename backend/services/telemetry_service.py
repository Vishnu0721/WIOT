"""Business logic for device registry, enrollment and telemetry storage."""

import secrets
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument

from backend import auth, database
from backend.models import DeviceRegistration, TelemetryIn

# Enrollment codes are typed by a human, so they use an unambiguous alphabet
# (no O/0, I/1) in short groups: WIOT-7K4P-92MX.
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value):
    """MongoDB returns naive UTC datetimes; compare them safely."""
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


# --------------------------------------------------------- enrollment ----

def generate_enrollment_code() -> str:
    groups = ["".join(secrets.choice(_CODE_ALPHABET) for _ in range(4)) for _ in range(2)]
    return "WIOT-" + "-".join(groups)


async def create_enrollment_code(
    max_uses: int = 1, ttl_hours: int = 24, note: str = ""
) -> dict:
    """Mint a one-time (by default) enrollment code.

    Only the hash is stored, so the plaintext code exists exactly once — in
    the response to the administrator who created it.
    """
    code = generate_enrollment_code()
    now = _now()
    document = {
        "code_hash": auth.hash_token(code),
        "max_uses": max(1, int(max_uses)),
        "uses": 0,
        "created_at": now,
        "expires_at": now + timedelta(hours=max(1, int(ttl_hours))),
        "revoked": False,
        "note": note,
    }
    await database.enrollment_codes().insert_one(document)
    return {
        "code": code,
        "max_uses": document["max_uses"],
        "expires_at": document["expires_at"].isoformat(),
    }


async def consume_enrollment_code(code: str) -> tuple[bool, str]:
    """Validate and atomically consume one use of an enrollment code.

    The find_one_and_update is the whole point: two agents enrolling at the
    same moment with a single-use code must not both succeed.
    """
    if not code or not code.strip():
        return False, "An enrollment code is required"

    code_hash = auth.hash_token(code.strip().upper())
    record = await database.enrollment_codes().find_one({"code_hash": code_hash})
    if record is None:
        return False, "Enrollment code is not recognised"
    if record.get("revoked"):
        return False, "Enrollment code has been revoked"
    expires = _aware(record.get("expires_at"))
    if expires and expires < _now():
        return False, "Enrollment code has expired"
    if record.get("uses", 0) >= record.get("max_uses", 1):
        return False, "Enrollment code has already been used"

    claimed = await database.enrollment_codes().find_one_and_update(
        {
            "code_hash": code_hash,
            "revoked": False,
            "$expr": {"$lt": ["$uses", "$max_uses"]},
        },
        {"$inc": {"uses": 1}, "$set": {"last_used_at": _now()}},
        return_document=ReturnDocument.AFTER,
    )
    if claimed is None:
        return False, "Enrollment code has already been used"
    return True, ""


async def revoke_enrollment_code(code: str) -> bool:
    result = await database.enrollment_codes().update_one(
        {"code_hash": auth.hash_token(code.strip().upper())}, {"$set": {"revoked": True}}
    )
    return result.modified_count > 0


async def list_enrollment_codes() -> list[dict]:
    """Codes without their hashes — the plaintext is unrecoverable by design."""
    cursor = database.enrollment_codes().find({}, {"_id": 0, "code_hash": 0})
    codes = await cursor.to_list(length=200)
    for entry in codes:
        for field in ("created_at", "expires_at", "last_used_at"):
            if isinstance(entry.get(field), datetime):
                entry[field] = entry[field].isoformat()
    return codes


async def enroll_device(registration: DeviceRegistration) -> tuple[dict, str]:
    """Register a device and issue it a unique token.

    Returns (device document, plaintext token). The plaintext is returned to
    the caller exactly once and never stored: only its hash is persisted.
    """
    token = auth.new_token()
    now = _now()

    document = await database.devices().find_one_and_update(
        {"device_id": registration.device_id},
        {
            "$set": {
                "hostname": registration.hostname,
                "platform": registration.platform,
                "agent_version": registration.agent_version,
                "webhook_url": registration.webhook_url,
                "token_hash": auth.hash_token(token),
                "token_status": "active",
                "token_issued_at": now,
                "last_seen": now,
                "status": "online",
            },
            "$setOnInsert": {"device_id": registration.device_id, "registered_at": now},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    document.pop("_id", None)
    document.pop("token_hash", None)
    return document, token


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
