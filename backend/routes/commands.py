"""The whole command lifecycle: send, collect, acknowledge.

    POST /api/send-command    a portal queues a command      (admin token)
    GET  /api/get-command     a device collects its next one (device token)
    POST /api/command-ack     a device reports what happened (device token)

One collection, `portal_commands`, holds the entire record of a command from
creation to outcome. There is no separate ack collection and no dispatch
queue: the document *is* the queue, and the ack is written back into it.

Delivery is by polling because a device behind NAT has no address this
backend could dial. `http://localhost:5000` on a hosted backend means the
backend's own container, never the user's PC — so the agent asks for work
rather than waiting to be told.

Device identity always comes from the authenticated token, never from the
request body. A device cannot collect or acknowledge another device's
commands by naming a different id.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from backend import database
from backend.auth import require_admin, require_device
from backend.models import CommandAckIn, SendCommandIn
from backend.services import telemetry_service

router = APIRouter(tags=["commands"])
logger = logging.getLogger("wiot.backend")

STATUS_PENDING = "pending"
STATUS_DISPATCHED = "dispatched"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"

# The only states an agent may report, and only from `dispatched`.
TERMINAL_STATUSES = (STATUS_COMPLETED, STATUS_FAILED)

# Envelope fields owned by this backend. Anything else on the document is
# an argument for the command (name, pid, target, threshold …) and is handed
# to the agent untouched.
_ENVELOPE = {"_id", "device_id", "command", "status", "ack",
             "created_at", "dispatched_at", "completed_at", "attempts"}


@router.post("/api/send-command")
async def send_command(
    request: SendCommandIn,
    _admin: str = Depends(require_admin),
):
    """Queue a command for a device.

    Returns as soon as the document is stored. A device that is asleep or
    offline collects the command when it comes back, so this does not fail
    merely because the machine is unreachable right now.
    """
    payload = request.model_dump()
    device_id = payload.pop("device_id")
    command = payload.pop("command")

    device = await telemetry_service.get_device(device_id)
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Unknown device '{device_id}'")

    document = {
        "_id": telemetry_service.new_command_id(),
        "device_id": device_id,
        "command": command,
        "status": STATUS_PENDING,
        "ack": None,
        "created_at": telemetry_service.utcnow(),
    }
    # Arguments the sender supplied ride along beside the envelope.
    document.update({k: v for k, v in payload.items() if k not in _ENVELOPE})

    try:
        await database.portal_commands().insert_one(dict(document))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=f"Database unavailable: {e}") from e

    logger.info("Command %s queued for %s (%s)", document["_id"], device_id, command)
    return {"status": "success", "command_id": document["_id"],
            "device_id": device_id, "command": command,
            "command_status": STATUS_PENDING}


@router.get("/api/get-command")
async def get_command(device: dict = Depends(require_device)):
    """Collect this device's oldest pending command.

    The claim is a single `find_one_and_update` conditional on the document
    still being `pending`. That is what makes simultaneous polls safe: the
    update is the arbitration point, so exactly one caller can ever win a
    given command however many race for it.

    Returns {"command": null} when there is nothing to do — the common case,
    twenty times a minute per device, so it is deliberately cheap.
    """
    device_id = device.get("device_id")

    try:
        claimed = await database.portal_commands().find_one_and_update(
            {"device_id": device_id, "status": STATUS_PENDING},
            {"$set": {"status": STATUS_DISPATCHED,
                      "dispatched_at": telemetry_service.utcnow()},
             "$inc": {"attempts": 1}},
            # Oldest first: a queue that reordered itself under load would
            # make "why did that run before this?" unanswerable.
            sort=[("created_at", 1)],
            return_document=True,
        )
    except Exception as e:  # noqa: BLE001 - a DB blip must not look like "no work"
        logger.warning("get-command failed for %s: %s", device_id, e)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=f"Database unavailable: {e}") from e

    if claimed is None:
        return {"command": None}

    logger.info("Command %s dispatched to %s (%s)",
                claimed["_id"], device_id, claimed.get("command"))

    response = {"command_id": claimed["_id"], "command": claimed.get("command")}
    # Command arguments, if the sender supplied any.
    for key, value in claimed.items():
        if key not in _ENVELOPE:
            response[key] = value.isoformat() if hasattr(value, "isoformat") else value
    return response


@router.post("/api/command-ack")
async def command_ack(
    ack: CommandAckIn,
    device: dict = Depends(require_device),
):
    """Record the outcome of a command this device was dispatched.

    Three things are verified before anything is written, and all three
    matter: the command exists, it belongs to *this* device, and it is
    currently `dispatched`. Without the second, any enrolled device could
    close out another's commands; without the third, a device could
    acknowledge work it was never given, or resolve the same command twice.

    All three are expressed as the update's filter, so they are checked
    atomically — an invalid transition cannot be written even under a race.
    """
    device_id = device.get("device_id")

    if ack.status not in TERMINAL_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"status must be one of {', '.join(TERMINAL_STATUSES)}")

    record = ack.ack.model_dump()
    record["received_at"] = telemetry_service.utcnow()

    stamp = "completed_at" if ack.status == STATUS_COMPLETED else "failed_at"

    try:
        updated = await database.portal_commands().find_one_and_update(
            {"_id": ack.command_id, "device_id": device_id, "status": STATUS_DISPATCHED},
            {"$set": {"status": ack.status, "ack": record,
                      stamp: telemetry_service.utcnow()}},
            return_document=True,
        )
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=f"Database unavailable: {e}") from e

    if updated is None:
        # Distinguish "not yours / not there" from "wrong state", without
        # revealing anything about a command belonging to another device.
        existing = await database.portal_commands().find_one(
            {"_id": ack.command_id, "device_id": device_id}, {"status": 1})
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                                detail=f"No command '{ack.command_id}' for this device")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(f"Command '{ack.command_id}' is '{existing.get('status')}', not "
                    f"'{STATUS_DISPATCHED}'; only a dispatched command can be acknowledged"))

    logger.info("Command %s acknowledged %s by %s", ack.command_id, ack.status, device_id)
    return {"status": "success", "command_id": ack.command_id,
            "command_status": ack.status}


@router.get("/api/commands/{device_id}", tags=["commands"])
async def command_history(device_id: str, _admin: str = Depends(require_admin)):
    """One device's command history, newest first — the portal's read side."""
    try:
        cursor = database.portal_commands().find(
            {"device_id": device_id}).sort("created_at", -1).limit(50)
        items = [_serialise(doc) async for doc in cursor]
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=f"Database unavailable: {e}") from e
    return {"status": "success", "count": len(items), "commands": items}


def _serialise(document: dict) -> dict:
    """JSON-safe, without renaming any field."""
    out = {}
    for key, value in document.items():
        out[key] = value.isoformat() if hasattr(value, "isoformat") else value
    if isinstance(out.get("ack"), dict):
        out["ack"] = {k: (v.isoformat() if hasattr(v, "isoformat") else v)
                      for k, v in out["ack"].items()}
    return out
