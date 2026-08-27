"""Admin-only read diagnostics for fleet / Atlas verification (P0)."""

from __future__ import annotations

from urllib.parse import urlparse

from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import (
    explain_mongo_error,
    get_devices_collection,
    is_mongo_configured,
)
from app.repositories.mongo.reader import MongoTelemetryReader
from app.schemas import FleetDeviceDiagOut, FleetDiagnosticsOut
from app.services.agent_webhook import (
    webhook_command_url,
    webhook_host_is_loopback,
)


class DiagnosticsService:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._mongo = MongoTelemetryReader(self._settings)

    def _webhook_registry_notes(self) -> list[str]:
        """Best-effort command-delivery readiness (does not change fleet reads)."""
        notes: list[str] = []
        try:
            devices = get_devices_collection(self._settings)
            total = devices.count_documents({})
            with_webhook = devices.count_documents(
                {
                    "webhook_url": {
                        "$type": "string",
                        "$ne": "",
                    }
                }
            )
        except PyMongoError as exc:
            notes.append(
                "Could not read Mongo `devices` registry for webhook readiness: "
                f"{explain_mongo_error(exc)}"
            )
            return notes

        notes.append(
            f"Agent registry (`devices`): {with_webhook}/{total} row(s) have a "
            "non-empty webhook_url (required for live Restart delivery)."
        )
        if total == 0:
            notes.append(
                "No registered agents yet — OS agent must POST /api/devices/register "
                "with webhook_url before Restart can leave the portal."
            )
        elif with_webhook == 0:
            notes.append(
                "Registry exists but no webhook_url values — Restart will return "
                "COMMAND_DELIVERY_FAILED until agents re-register with a reachable URL."
            )

        token_set = bool(self._settings.resolved_webhook_auth_token)
        notes.append(
            "Portal webhook auth token is "
            + (
                "set (will send X-Auth-Token)."
                if token_set
                else "unset — OK only if the agent also has WEBHOOK_AUTH_TOKEN empty."
            )
        )

        try:
            sample = devices.find_one(
                {"webhook_url": {"$type": "string", "$ne": ""}},
                {"webhook_url": 1, "device_id": 1},
            )
        except PyMongoError:
            sample = None
        if sample:
            raw_url = str(sample.get("webhook_url") or "").strip()
            posted = webhook_command_url(raw_url)
            notes.append(f"Sample command POST URL: {posted}")
            if raw_url.rstrip("/").lower().endswith("/command"):
                notes.append(
                    "A registry webhook_url already ends with /command — "
                    "the portal posts to that path as-is (does not append /command again)."
                )
            if webhook_host_is_loopback(raw_url):
                notes.append(
                    "A registered webhook_url uses localhost — delivery only works "
                    "when the portal API runs on the same machine as the agent."
                )
            host = urlparse(raw_url).hostname
            if host:
                notes.append(
                    f"Agent must listen on the host in webhook_url ({host}) "
                    "and allow-list restart / shutdown / ota_update / execute_shell / "
                    "start_process / stop_process / suspend_process / resume_process / "
                    "set_process_priority / free_cpu (and rdp_reset if used)."
                )
        return notes

    def fleet(self) -> FleetDiagnosticsOut:
        if not is_mongo_configured(self._settings):
            return FleetDiagnosticsOut(
                mongoConfigured=False,
                mongoReachable=False,
                notes=[
                    "MONGODB_URI / WIOT_MONGODB_URI is not set — "
                    "portal has no Atlas fleet (empty unless WIOT_DEMO_FLEET=true).",
                    "Live Restart delivery requires Mongo + a devices.webhook_url row.",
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

        notes = list(raw["notes"])
        notes.append(
            "Architecture: OS agent writes Atlas (via osagent backend); "
            "this portal API reads telemetry/alerts/devices and delivers "
            "Restart to devices.webhook_url. "
            "POST /api/v1/telemetry/batch is a demo ingest path only "
            "(in-memory) — not the live Atlas write path."
        )
        notes.extend(self._webhook_registry_notes())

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
            notes=notes,
        )
