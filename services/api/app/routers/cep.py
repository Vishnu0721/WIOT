from fastapi import APIRouter, Depends

from app.deps import AuthenticatedUser, require_roles
from app.schemas import (
    CepRuleCreateIn,
    CepRuleOut,
    CepRulePatchIn,
    SuccessEnvelope,
    UserRole,
)
from app.services.cep_service import CepService

router = APIRouter(prefix="/cep/rules", tags=["cep"])


@router.get("", response_model=SuccessEnvelope[list[CepRuleOut]])
def list_cep_rules(
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
) -> SuccessEnvelope[list[CepRuleOut]]:
    return SuccessEnvelope(data=CepService().list_rules())


@router.post("", response_model=SuccessEnvelope[CepRuleOut])
def create_cep_rule(
    payload: CepRuleCreateIn,
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
) -> SuccessEnvelope[CepRuleOut]:
    return SuccessEnvelope(data=CepService().create_rule(payload))


@router.patch("/{rule_id}", response_model=SuccessEnvelope[CepRuleOut])
def patch_cep_rule(
    rule_id: str,
    payload: CepRulePatchIn,
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
) -> SuccessEnvelope[CepRuleOut]:
    return SuccessEnvelope(data=CepService().patch_rule(rule_id, payload))
