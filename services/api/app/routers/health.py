from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.schemas import HealthOut, SuccessEnvelope

router = APIRouter(tags=["health"])


@router.get("/health", response_model=SuccessEnvelope[HealthOut])
def health(settings: Settings = Depends(get_settings)) -> SuccessEnvelope[HealthOut]:
    return SuccessEnvelope(
        data=HealthOut(
            status="ok",
            service=settings.app_name,
            env=settings.env,
            storage="memory",
        )
    )
