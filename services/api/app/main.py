from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.errors import AppError, app_error_handler, http_error_handler
from app.routers import alerts, auth, commands, devices, health, telemetry, users


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "wIoT Part 2 Phase 1 — FastAPI foundation with in-memory storage. "
            "MongoDB arrives in Phase 2."
        ),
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

    application.include_router(health.router)
    application.include_router(auth.router, prefix="/api/v1")
    application.include_router(devices.router, prefix="/api/v1")
    application.include_router(commands.router, prefix="/api/v1")
    application.include_router(telemetry.router, prefix="/api/v1")
    application.include_router(alerts.router, prefix="/api/v1")
    application.include_router(users.router, prefix="/api/v1")

    return application


app = create_app()
