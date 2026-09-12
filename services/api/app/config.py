import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_API_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _API_ROOT.parent.parent
_ENV_FILE = _API_ROOT / ".env"

# Allow agent-style root `.env` (MONGODB_URI) without forcing secrets into api/.env.
# interpolate=False keeps literal $ characters in secrets (e.g. NOTEIFY_API_KEY).
load_dotenv(_REPO_ROOT / ".env", override=False, interpolate=False)
load_dotenv(_ENV_FILE, override=True, interpolate=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE) if _ENV_FILE.exists() else ".env",
        env_file_encoding="utf-8",
        env_prefix="WIOT_",
        extra="ignore",
    )

    app_name: str = "wIoT API"
    env: str = "development"
    secret_key: str = "change-me-phase1-dev-secret-key"
    access_token_minutes: int = Field(default=480, ge=5, le=60 * 24 * 14)
    agent_api_key: str = "wiot-agent-dev-key"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    algorithm: str = "HS256"
    realtime_enabled: bool = True
    realtime_url: str = "http://127.0.0.1:8010"
    realtime_notify_key: str = "wiot-realtime-notify-dev-key"
    realtime_timeout_seconds: float = Field(default=1.5, ge=0.2, le=10.0)
    mongodb_uri: str = ""
    mongodb_database: str = "wiot"
    mongodb_collection: str = "telemetry"
    mongodb_alerts_collection: str = "alerts"
    mongodb_cep_rules_collection: str = "cep_rules"
    mongodb_cep_streaks_collection: str = "cep_streaks"
    mongodb_devices_collection: str = "devices"
    mongodb_portal_commands_collection: str = "portal_commands"
    mongodb_portal_users_collection: str = "portal_users"
    # Portal-only display names (never overwrite agent device_name / hostname)
    mongodb_portal_device_aliases_collection: str = "portal_device_aliases"
    webhook_auth_token: str = ""
    agent_webhook_timeout_seconds: float = Field(default=20.0, ge=2.0, le=60.0)
    # queue = store pending for agent poll (default); webhook = push and fail HTTP if unreachable
    command_delivery_mode: str = "queue"
    # Teammate Render command backend (server-side only — never expose to Vite).
    command_backend_url: str = "https://wiot-backend.onrender.com"
    command_backend_token: str = ""
    # Optional portal-side OTA host allow-list (comma-separated). Empty = defer to agent.
    ota_allowed_hosts: str = ""
    local_cache_enabled: bool = True
    local_cache_dir: str = ""
    # When Atlas is not configured: seed Build Server / Edge Gateway only if true.
    # Default false so a fresh clone without Mongo never looks like a live fleet.
    demo_fleet: bool = False
    alert_evaluator_enabled: bool = True
    alert_eval_seconds: int = Field(default=45, ge=15, le=600)
    alert_cpu_percent: float = Field(default=90.0, ge=1.0, le=100.0)
    alert_memory_percent: float = Field(default=90.0, ge=1.0, le=100.0)
    alert_offline_seconds: int = Field(default=300, ge=60, le=86_400)
    # Noteify email OTP (also read via NOTEIFY_* without WIOT_ prefix — see resolved_*)
    noteify_api_key: str = ""
    noteify_email_url: str = ""
    noteify_timeout_ms: int = Field(default=10_000, ge=1_000, le=30_000)
    noteify_test_email: str = ""
    otp_ttl_seconds: int = Field(default=600, ge=60, le=3_600)
    otp_min_interval_seconds: int = Field(default=60, ge=15, le=600)
    otp_max_attempts: int = Field(default=5, ge=3, le=20)
    # Skip Noteify HTTP; keep code only for local smoke (never enable in production)
    otp_dry_run: bool = False

    @field_validator("secret_key", "agent_api_key", "realtime_notify_key")
    @classmethod
    def non_empty_secret(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Secret values must not be empty")
        return cleaned

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_mongodb_uri(self) -> str:
        return (self.mongodb_uri or os.getenv("MONGODB_URI") or "").strip()

    @property
    def resolved_mongodb_database(self) -> str:
        return (
            self.mongodb_database
            or os.getenv("DATABASE_NAME")
            or "wiot"
        ).strip()

    @property
    def resolved_mongodb_collection(self) -> str:
        return (
            self.mongodb_collection
            or os.getenv("COLLECTION_NAME")
            or "telemetry"
        ).strip()

    @property
    def resolved_mongodb_alerts_collection(self) -> str:
        return (self.mongodb_alerts_collection or "alerts").strip()

    @property
    def resolved_mongodb_cep_rules_collection(self) -> str:
        return (self.mongodb_cep_rules_collection or "cep_rules").strip()

    @property
    def resolved_mongodb_cep_streaks_collection(self) -> str:
        return (self.mongodb_cep_streaks_collection or "cep_streaks").strip()

    @property
    def resolved_mongodb_devices_collection(self) -> str:
        return (
            self.mongodb_devices_collection
            or os.getenv("DEVICES_COLLECTION")
            or "devices"
        ).strip()

    @property
    def resolved_mongodb_portal_commands_collection(self) -> str:
        """Portal-owned command history — not the osagent `commands` collection."""
        return (self.mongodb_portal_commands_collection or "portal_commands").strip()

    @property
    def resolved_mongodb_portal_users_collection(self) -> str:
        """Portal-owned durable users — seed demo accounts once when empty."""
        return (self.mongodb_portal_users_collection or "portal_users").strip()

    @property
    def resolved_mongodb_portal_device_aliases_collection(self) -> str:
        """Portal display-name overrides keyed by stable agent inventory id."""
        return (
            self.mongodb_portal_device_aliases_collection or "portal_device_aliases"
        ).strip()

    @property
    def resolved_webhook_auth_token(self) -> str:
        """Token the OS agent expects as X-Auth-Token on /command."""
        return (
            self.webhook_auth_token
            or os.getenv("WEBHOOK_AUTH_TOKEN")
            or ""
        ).strip()

    @property
    def resolved_command_delivery_mode(self) -> str:
        """queue (agent pull) or webhook (push to agent listener)."""
        raw = (
            self.command_delivery_mode
            or os.getenv("COMMAND_DELIVERY_MODE")
            or "queue"
        ).strip().lower()
        return raw if raw in {"queue", "webhook"} else "queue"

    @property
    def resolved_command_backend_url(self) -> str:
        """Teammate Render base URL for /api/send-command and history."""
        return (
            self.command_backend_url
            or os.getenv("COMMAND_BACKEND_URL")
            or "https://wiot-backend.onrender.com"
        ).strip().rstrip("/")

    @property
    def resolved_command_backend_token(self) -> str:
        """Render ADMIN_TOKEN — server-side only (never VITE_*)."""
        return (
            self.command_backend_token
            or os.getenv("COMMAND_BACKEND_TOKEN")
            or os.getenv("ADMIN_TOKEN")
            or ""
        ).strip()

    @property
    def resolved_ota_allowed_hosts(self) -> set[str]:
        """Optional portal pre-check hosts for OTA package URLs (lowercase)."""
        raw = self.ota_allowed_hosts or os.getenv("OTA_ALLOWED_HOSTS") or ""
        return {
            part.strip().lower()
            for part in raw.split(",")
            if part.strip()
        }

    @property
    def resolved_noteify_api_key(self) -> str:
        """Noteify apikey — server-side only (never VITE_*)."""
        return (
            self.noteify_api_key
            or os.getenv("NOTEIFY_API_KEY")
            or os.getenv("WIOT_NOTEIFY_API_KEY")
            or ""
        ).strip()

    @property
    def resolved_noteify_email_url(self) -> str:
        return (
            self.noteify_email_url
            or os.getenv("NOTEIFY_EMAIL_URL")
            or os.getenv("WIOT_NOTEIFY_URL")
            or "https://noteify.org/email/"
        ).strip()

    @property
    def resolved_noteify_timeout_seconds(self) -> float:
        raw_ms = self.noteify_timeout_ms
        env_ms = os.getenv("NOTEIFY_TIMEOUT_MS") or os.getenv("WIOT_NOTEIFY_TIMEOUT_MS")
        if env_ms and str(env_ms).strip().isdigit():
            raw_ms = int(str(env_ms).strip())
        return max(1.0, min(30.0, float(raw_ms) / 1000.0))

    @property
    def resolved_noteify_test_email(self) -> str:
        """Optional forced recipient in development only.

        Ignores empty/placeholder values so a bad NOTEIFY_TEST_EMAIL cannot
        silently swallow OTP mail (e.g. test_email or quoted junk).
        """
        raw = (
            self.noteify_test_email
            or os.getenv("NOTEIFY_TEST_EMAIL")
            or ""
        ).strip().lower()
        # Strip ASCII / curly quotes often pasted from docs.
        raw = raw.strip(" \t\"'`“”‘’")
        if not raw or "@" not in raw:
            return ""
        local, _, domain = raw.partition("@")
        if not local or "." not in domain:
            return ""
        # Reject obvious placeholders.
        if local in {"test", "test_email", "example", "user", "email"}:
            return ""
        return raw

    @property
    def resolved_otp_dry_run(self) -> bool:
        if self.otp_dry_run:
            return True
        flag = (os.getenv("WIOT_OTP_DRY_RUN") or "").strip().lower()
        return flag in {"1", "true", "yes", "on"}

    @property
    def noteify_configured(self) -> bool:
        return bool(self.resolved_noteify_api_key) and bool(
            self.resolved_noteify_email_url
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
