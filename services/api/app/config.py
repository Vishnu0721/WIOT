from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="WIOT_",
        extra="ignore",
    )

    app_name: str = "wIoT API"
    env: str = "development"
    secret_key: str = "change-me-phase1-dev-secret-key"
    access_token_minutes: int = 480
    agent_api_key: str = "wiot-agent-dev-key"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    algorithm: str = "HS256"
    realtime_enabled: bool = True
    realtime_url: str = "http://127.0.0.1:8010"
    realtime_notify_key: str = "wiot-realtime-notify-dev-key"
    realtime_timeout_seconds: float = 1.5

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
