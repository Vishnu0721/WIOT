from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.errors import AppError, app_error_handler, error_body, http_error_handler
from app.realtime.publisher import shutdown_realtime_publisher
from app.repositories.mongo.client import close_mongo_client, is_mongo_configured
from app.services.agent_webhook import close_agent_webhook_client
from app.services.command_backend_proxy import (
    close_command_backend_client,
    warm_command_backend,
)
from app.routers import (
    agent_commands,
    alerts,
    assistant,
    auth,
    cep,
    commands,
    devices,
    diagnostics,
    health,
    telemetry,
    users,
)
from app.services.alert_evaluator import run_alert_evaluator_loop

logger = logging.getLogger("wiot.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    settings = get_settings()
    storage = "mongo+memory" if is_mongo_configured(settings) else "memory"
    logger.info("wIoT API starting (storage=%s)", storage)

    stop_event = asyncio.Event()
    evaluator_task: asyncio.Task | None = None
    if is_mongo_configured(settings) and settings.alert_evaluator_enabled:
        evaluator_task = asyncio.create_task(
            run_alert_evaluator_loop(stop_event, settings),
            name="wiot-alert-evaluator",
        )

    # Wake Render in the background so first send-command is less likely to 502.
    warmup_task = asyncio.create_task(
        asyncio.to_thread(warm_command_backend, settings),
        name="wiot-command-backend-warmup",
    )

    try:
        yield
    finally:
        stop_event.set()
        warmup_task.cancel()
        if evaluator_task is not None:
            try:
                await asyncio.wait_for(evaluator_task, timeout=10)
            except (TimeoutError, asyncio.CancelledError):
                evaluator_task.cancel()
        close_mongo_client()
        close_agent_webhook_client()
        close_command_backend_client()
        shutdown_realtime_publisher()
        logger.info("wIoT API shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "wIoT API — JWT auth, device inventory, telemetry, CEP v1 rules, "
            "and a data-backed fleet assistant. Devices, alerts, CEP rules, "
            "portal_commands, and portal_users use MongoDB Atlas when "
            "WIOT_MONGODB_URI / MONGODB_URI is set; without Mongo, auth uses "
            "in-memory demo users and the fleet stays empty unless "
            "WIOT_DEMO_FLEET=true."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.add_exception_handler(AppError, app_error_handler)
    application.add_exception_handler(HTTPException, http_error_handler)

    @application.exception_handler(Exception)
    async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled API error: %s", exc)
        return JSONResponse(
            status_code=500,
            content=error_body("INTERNAL_ERROR", "An unexpected server error occurred."),
        )

    application.include_router(health.router)
    application.include_router(auth.router, prefix="/api/v1")
    application.include_router(auth.branding_router, prefix="/api/v1")
    application.include_router(devices.router, prefix="/api/v1")
    application.include_router(diagnostics.router, prefix="/api/v1")
    application.include_router(commands.router, prefix="/api/v1")
    application.include_router(agent_commands.router, prefix="/api/v1")
    application.include_router(telemetry.router, prefix="/api/v1")
    application.include_router(alerts.router, prefix="/api/v1")
    application.include_router(cep.router, prefix="/api/v1")
    application.include_router(assistant.router, prefix="/api/v1")
    application.include_router(users.router, prefix="/api/v1")

    return application


app = create_app()
