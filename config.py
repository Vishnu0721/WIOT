"""Configuration management: local JSON settings + .env secrets."""

import json
import os
import socket
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"

# --- Environment-backed settings (secrets / deployment-specific) ---
MONGODB_URI = os.getenv("MONGODB_URI", "")
DATABASE_NAME = os.getenv("DATABASE_NAME", "wiot")
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "telemetry")
WEBHOOK_AUTH_TOKEN = os.getenv("WEBHOOK_AUTH_TOKEN", "")
PING_TARGET_HOST = os.getenv("PING_TARGET_HOST", "8.8.8.8")

# --- User-editable settings persisted to config.json ---
DEFAULT_CONFIG = {
    "enabled_metrics": {
        "cpu_utilization": True,
        "memory_utilization": True,
        "running_threads": True,
        "running_applications": True,
        "network_response_time": True,
        "remote_desktop_connections": True,
    },
    "collection_interval": 5,
    "webhook_url": "http://localhost:5000",
}


def get_device_name() -> str:
    return socket.gethostname()


def load_config() -> dict:
    """Load config.json, filling in any missing keys with defaults.

    Creates the file with defaults if it doesn't exist yet, and tolerates
    a corrupt/partial file by falling back to defaults instead of crashing
    the app on startup.
    """
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
        return json.loads(json.dumps(DEFAULT_CONFIG))

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return json.loads(json.dumps(DEFAULT_CONFIG))

    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    merged.update({k: v for k, v in data.items() if k != "enabled_metrics"})
    if isinstance(data.get("enabled_metrics"), dict):
        merged["enabled_metrics"].update(data["enabled_metrics"])
    return merged


def save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
