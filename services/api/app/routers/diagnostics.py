from fastapi import APIRouter, Depends

from app.deps import AuthenticatedUser, require_roles
from app.schemas import FleetDiagnosticsOut, SuccessEnvelope, UserRole
from app.services.diagnostics_service import DiagnosticsService

router = APIRouter(prefix="/diagnostics", tags=["diagnostics"])


@router.get("/fleet", response_model=SuccessEnvelope[FleetDiagnosticsOut])
def fleet_diagnostics(
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
) -> SuccessEnvelope[FleetDiagnosticsOut]:
    """P0 verify: distinct names vs docs, freshness, missing device_name."""
    return SuccessEnvelope(data=DiagnosticsService().fleet())
