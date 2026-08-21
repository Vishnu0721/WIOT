"""wIoT backend — the only tier with MongoDB access.

Agents authenticate with a device token and speak HTTP to this service; it
owns the database driver, the connection string, and all persistence.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend import database
from backend.routes import commands, devices, telemetry

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("wiot.backend")

API_VERSION = "1.0.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    target = database.describe_target()
    if await database.ping():
        logger.info("Connected to MongoDB: %s", target)
        try:
            await database.ensure_indexes()
        except Exception as e:  # noqa: BLE001 - index setup must not block startup
            logger.warning("Could not create indexes: %s", e)
    else:
        # Start anyway so /api/health can report the failure instead of the
        # process dying at boot.
        logger.warning("MongoDB unreachable at startup (%s): %s", target, database.ping.last_error)
        if "mongodb.net" in target:
            logger.warning(
                "Atlas refuses connections from IPs that are not on its Network Access list. "
                "Add this machine's IP in Atlas, or switch MONGODB_URI to the local fallback "
                "in backend/.env."
            )
    yield
    database.close()


app = FastAPI(title="wIoT Backend", version=API_VERSION, lifespan=lifespan)

app.include_router(devices.router)
app.include_router(devices.codes_router)
app.include_router(telemetry.router)
app.include_router(commands.router)


@app.get("/api/health", tags=["health"])
async def health():
    """Unauthenticated liveness probe, including database reachability."""
    db_ok = await database.ping()
    return {
        "status": "ok",
        "version": API_VERSION,
        "database": "connected" if db_ok else "unavailable",
    }
