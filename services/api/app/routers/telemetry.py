from fastapi import APIRouter, Depends

from app.deps import get_uow, require_agent_key
from app.repositories.interfaces import UnitOfWork
from app.schemas import SuccessEnvelope, TelemetryBatchIn
from app.services.telemetry_service import TelemetryService

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


@router.post("/batch", response_model=SuccessEnvelope[dict])
def ingest_batch(
    payload: TelemetryBatchIn,
    _: None = Depends(require_agent_key),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[dict]:
    result = TelemetryService(uow).ingest_batch(payload)
    return SuccessEnvelope(data=result)
