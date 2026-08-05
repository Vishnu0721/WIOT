from fastapi import APIRouter, Depends
import httpx

from app.config import Settings, get_settings
from app.schemas import HealthOut, SuccessEnvelope

router = APIRouter(tags=["health"])


def _realtime_status(settings: Settings) -> dict:
    if not settings.realtime_enabled:
        return {"configured": False, "reachable": False, "status": "disabled"}

    url = settings.realtime_url.rstrip("/") + "/health"
    try:
        with httpx.Client(timeout=0.8) as client:
            response = client.get(url)
            if response.status_code == 200:
                return {"configured": True, "reachable": True, "status": "ok"}
            return {
                "configured": True,
                "reachable": False,
                "status": f"http_{response.status_code}",
            }
    except Exception:  # noqa: BLE001
        return {"configured": True, "reachable": False, "status": "unreachable"}


@router.get("/health", response_model=SuccessEnvelope[dict])
def health(settings: Settings = Depends(get_settings)) -> SuccessEnvelope[dict]:
    realtime = _realtime_status(settings)
    overall = "ok"
    # API itself is healthy even if realtime is down (degraded, not failed).
    if realtime["configured"] and not realtime["reachable"]:
        overall = "degraded"

    return SuccessEnvelope(
        data={
            "status": overall,
            "service": settings.app_name,
            "env": settings.env,
            "storage": "memory",
            "realtime": realtime,
            "version": "0.1.0",
        }
    )


@router.get("/health/live", response_model=SuccessEnvelope[HealthOut])
def liveness(settings: Settings = Depends(get_settings)) -> SuccessEnvelope[HealthOut]:
    return SuccessEnvelope(
        data=HealthOut(
            status="ok",
            service=settings.app_name,
            env=settings.env,
            storage="memory",
        )
    )
