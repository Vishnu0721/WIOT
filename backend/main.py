"""wIoT backend — the only tier with MongoDB access.

Agents authenticate with a device token and speak HTTP to this service; it
owns the database driver, the connection string, and all persistence.
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend import command_watcher, database
from backend.routes import commands, devices, telemetry

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("wiot.backend")

API_VERSION = "1.1.0"

# Surfaced by /api/health so a deployment can be identified at a glance.
# A partial or stale deploy is otherwise invisible until a request fails:
# this is what turned a half-updated Render service into an opaque HTTP 500.
FEATURES = ("command-polling", "command-recovery")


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

    # Starts regardless of whether MongoDB answered just now: the sweep
    # survives its own failures, so a database that comes up a minute later
    # is picked up without restarting the API.
    await command_watcher.watcher.start()

    yield

    # Stop the sweeper before closing the driver, or its in-flight query
    # fails against a connection that has already gone away.
    await command_watcher.watcher.stop()
    database.close()


app = FastAPI(title="wIoT Backend", version=API_VERSION, lifespan=lifespan)

app.include_router(devices.router)
app.include_router(telemetry.router)
app.include_router(commands.router)


@app.get("/api/health", tags=["health"])
async def health():
    """Unauthenticated liveness probe, including database reachability.

    Reports the recovery sweeper too, and the deployment's identity, so a
    stale or partial deploy is visible here rather than showing up later as
    an unexplained error on some other endpoint.
    """
    db_ok = await database.ping()
    return {
        "status": "ok",
        "version": API_VERSION,
        "database": "connected" if db_ok else "unavailable",
        "features": list(FEATURES),
        "public_base_url": os.getenv("PUBLIC_BASE_URL", "") or None,
        "command_recovery": command_watcher.watcher.stats(),
    }
