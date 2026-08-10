"""Admin-only read diagnostics for fleet / Atlas verification (P0)."""

from __future__ import annotations

from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import is_mongo_configured
from app.repositories.mongo.reader import MongoTelemetryReader
from app.schemas import FleetDeviceDiagOut, FleetDiagnosticsOut


class DiagnosticsService:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._mongo = MongoTelemetryReader(self._settings)

    def fleet(self) -> FleetDiagnosticsOut:
        if not is_mongo_configured(self._settings):
            return FleetDiagnosticsOut(
                mongoConfigured=False,
                mongoReachable=False,
                notes=[
                    "MONGODB_URI / WIOT_MONGODB_URI is not set — "
                    "portal is using in-memory demo devices."
                ],
            )

        # Prefer a real read over a separate short ping — a 1–2s ping can
        # false-negative while list_devices still succeeds on the shared client.
        try:
            raw = self._mongo.fleet_diagnostics()
        except PyMongoError as exc:
            detail = explain_mongo_error(exc)
            return FleetDiagnosticsOut(
                mongoConfigured=True,
                mongoReachable=False,
                database=self._settings.resolved_mongodb_database,
                collection=self._settings.resolved_mongodb_collection,
                notes=[
                    "MongoDB is configured but the diagnostics read failed "
                    "(often Atlas Network Access / IP allowlist).",
                    detail,
                ],
                error="mongo_unreachable",
            )

        return FleetDiagnosticsOut(
            mongoConfigured=True,
            mongoReachable=True,
            database=raw["database"],
            collection=raw["collection"],
            documentCount=raw["documentCount"],
            distinctDeviceNameCount=raw["distinctDeviceNameCount"],
            portalDeviceCount=raw["portalDeviceCount"],
            missingOrInvalidDeviceNameCount=raw["missingOrInvalidDeviceNameCount"],
            portalStyleDocCount=raw.get("portalStyleDocCount", 0),
            osagentStyleDocCount=raw.get("osagentStyleDocCount", 0),
            newestTelemetryAt=raw["newestTelemetryAt"],
            devices=[FleetDeviceDiagOut.model_validate(d) for d in raw["devices"]],
            notes=list(raw["notes"]),
        )
