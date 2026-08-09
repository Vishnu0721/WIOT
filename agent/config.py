"""Agent configuration: local JSON settings + .env deployment values.

This module deliberately knows nothing about MongoDB. The agent reaches the
database only indirectly, through the backend's HTTP API, so no connection
string or database credential is ever loaded, stored, or bundled here.
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv

import metric_catalog
import secure_store
from device_identity import DATA_DIR

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"

load_dotenv(BASE_DIR / ".env")

# --- Environment-backed defaults (first run / fallback) ---
ENV_SERVER_URL = os.getenv("WIOT_SERVER_URL", "http://localhost:8000")
ENV_DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "")
WEBHOOK_AUTH_TOKEN = os.getenv("WEBHOOK_AUTH_TOKEN", "")
PING_TARGET_HOST = os.getenv("PING_TARGET_HOST", "8.8.8.8")

DEFAULT_CONFIG = {
    # Only metrics this platform actually supports — on Linux there is no
    # Remote Desktop Connections entry at all.
    "enabled_metrics": {key: True for key in metric_catalog.SUPPORTED_METRIC_KEYS},
    "collection_interval": 5,
    "server_url": ENV_SERVER_URL,
    "webhook_url": "http://localhost:5000",
}


def load_config() -> dict:
    """Load config.json, filling in any missing keys with defaults.

    A corrupt or partial file falls back to defaults instead of crashing the
    app on startup.
    """
    merged = json.loads(json.dumps(DEFAULT_CONFIG))

    if not CONFIG_PATH.exists():
        save_config(merged)
        return merged

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return merged

    if not isinstance(data, dict):
        return merged

    merged.update({k: v for k, v in data.items() if k != "enabled_metrics"})
    if isinstance(data.get("enabled_metrics"), dict):
        # Ignore metrics this platform does not support: a config.json written
        # on Windows must not switch on Remote Desktop Connections here.
        merged["enabled_metrics"].update(
            {
                k: v
                for k, v in data["enabled_metrics"].items()
                if k in metric_catalog.SUPPORTED_METRIC_KEYS
            }
        )
    return merged


def save_config(cfg: dict) -> None:
    """Persist settings. The device token is never written here — it goes to
    the OS keystore via secure_store instead."""
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def get_device_token() -> str:
    """Token from the OS keystore, falling back to .env on first run."""
    return secure_store.load_token() or ENV_DEVICE_TOKEN


def set_device_token(token: str) -> None:
    secure_store.save_token(token)


__all__ = [
    "BASE_DIR",
    "CONFIG_PATH",
    "DATA_DIR",
    "DEFAULT_CONFIG",
    "PING_TARGET_HOST",
    "WEBHOOK_AUTH_TOKEN",
    "get_device_token",
    "load_config",
    "save_config",
    "set_device_token",
]
