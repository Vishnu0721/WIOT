from fastapi import APIRouter, Depends
import httpx

from app.config import Settings, get_settings
from app.repositories.mongo.client import is_mongo_configured, ping_mongo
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


def _storage_status(settings: Settings) -> dict:
    if not is_mongo_configured(settings):
        return {"mode": "memory", "mongoConfigured": False, "mongoReachable": False}
    # Allow Atlas a few seconds on /health — 1s caused false "unreachable" banners
    # while fleet reads still succeeded on the shared client.
    reachable = ping_mongo(settings, timeout_ms=3000)
    return {
        "mode": "mongo+memory" if reachable else "memory-fallback",
        "mongoConfigured": True,
        "mongoReachable": reachable,
        "database": settings.resolved_mongodb_database,
        "collection": settings.resolved_mongodb_collection,
        "alertsCollection": settings.resolved_mongodb_alerts_collection,
        "cepRulesCollection": settings.resolved_mongodb_cep_rules_collection,
        "localCacheEnabled": settings.local_cache_enabled,
        "alertEvaluatorEnabled": settings.alert_evaluator_enabled,
        "alertEvalSeconds": settings.alert_eval_seconds,
    }


@router.get("/health", response_model=SuccessEnvelope[dict])
def health(settings: Settings = Depends(get_settings)) -> SuccessEnvelope[dict]:
    realtime = _realtime_status(settings)
    storage = _storage_status(settings)
    overall = "ok"
    # API itself is healthy even if realtime is down (degraded, not failed).
    if realtime["configured"] and not realtime["reachable"]:
        overall = "degraded"
    if storage["mongoConfigured"] and not storage["mongoReachable"]:
        overall = "degraded"

    return SuccessEnvelope(
        data={
            "status": overall,
            "service": settings.app_name,
            "env": settings.env,
            "storage": storage["mode"],
            "storageDetail": storage,
            "realtime": realtime,
            "commandBackend": {
                "configured": bool(settings.resolved_command_backend_token),
                "url": settings.resolved_command_backend_url,
            },
            "auth": {
                "passwordLogin": True,
                "emailCodeLogin": bool(
                    settings.resolved_otp_dry_run or settings.noteify_configured
                ),
                "noteifyConfigured": settings.noteify_configured,
                "otpDryRun": settings.resolved_otp_dry_run,
            },
            "version": "0.1.0",
        }
    )


@router.get("/health/live", response_model=SuccessEnvelope[HealthOut])
def liveness(settings: Settings = Depends(get_settings)) -> SuccessEnvelope[HealthOut]:
    storage = _storage_status(settings)
    return SuccessEnvelope(
        data=HealthOut(
            status="ok",
            service=settings.app_name,
            env=settings.env,
            storage=storage["mode"],
        )
    )
