"""Agent pull + ACK for portal_commands (X-API-Key).

Portal queues commands; the OS agent polls pending rows, claims, executes,
then ACKs. The website never talks to the agent directly.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.deps import get_uow, require_agent_key
from app.repositories.interfaces import UnitOfWork
from app.schemas import CommandAckIn, CommandOut, SuccessEnvelope
from app.services.command_service import CommandService

router = APIRouter(prefix="/agent/commands", tags=["agent-commands"])


@router.get("/pending", response_model=SuccessEnvelope[list[CommandOut]])
def list_pending(
    device_id: str = Query(..., alias="deviceId", min_length=1),
    _: None = Depends(require_agent_key),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[list[CommandOut]]:
    """Return queued commands for this device (agent poll every few seconds)."""
    return SuccessEnvelope(data=CommandService(uow).list_pending_for_device(device_id))


@router.post("/{command_id}/claim", response_model=SuccessEnvelope[CommandOut])
def claim_command(
    command_id: str,
    device_id: str = Query(..., alias="deviceId", min_length=1),
    _: None = Depends(require_agent_key),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[CommandOut]:
    """Mark queued → sent (dispatched) when the agent starts the job."""
    return SuccessEnvelope(
        data=CommandService(uow).claim_for_agent(command_id, device_id)
    )


@router.post("/{command_id}/ack", response_model=SuccessEnvelope[CommandOut])
def ack_command(
    command_id: str,
    payload: CommandAckIn,
    device_id: str = Query(..., alias="deviceId", min_length=1),
    _: None = Depends(require_agent_key),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[CommandOut]:
    """Agent finished — success → acked (completed), failure → failed."""
    return SuccessEnvelope(
        data=CommandService(uow).ack_from_agent(
            command_id,
            device_id,
            success=payload.success,
            message=payload.message,
        )
    )
