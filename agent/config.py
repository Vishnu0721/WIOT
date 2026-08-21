"""Agent configuration: local JSON settings + .env deployment values.

This module deliberately knows nothing about MongoDB. The agent reaches the
database only indirectly, through the backend's HTTP API, so no connection
string or database credential is ever loaded, stored, or bundled here.
"""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

import metric_catalog
import secure_store
from device_identity import DATA_DIR

IS_FROZEN = getattr(sys, "frozen", False)

# When packaged with PyInstaller the agent lives next to its .env, so the
# directory of the executable is the configuration root. In a source checkout
# that is the agent package directory.
BASE_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent


def _writable_config_path() -> Path:
    """Prefer config.json beside the agent; fall back to the per-user data
    directory when that location is read-only (e.g. installed under
    Program Files), so settings can always be saved."""
    candidate = BASE_DIR / "config.json"
    if candidate.exists():
        return candidate
    try:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        probe = BASE_DIR / ".wiot-write-test"
        probe.touch()
        probe.unlink()
        return candidate
    except OSError:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        return DATA_DIR / "config.json"


CONFIG_PATH = _writable_config_path()

load_dotenv(BASE_DIR / ".env")

# --- Environment-backed defaults (first run / fallback) ---
ENV_SERVER_URL = os.getenv("WIOT_SERVER_URL", "http://localhost:8000")
# Optional: the agent obtains its own token by enrolling on first run. This
# is only a fallback for a pre-provisioned token.
ENV_DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "")
# One-time enrollment code used exactly once, on first run.
ENV_ENROLLMENT_CODE = os.getenv("WIOT_ENROLLMENT_CODE", "")
WEBHOOK_AUTH_TOKEN = os.getenv("WEBHOOK_AUTH_TOKEN", "")
PING_TARGET_HOST = os.getenv("PING_TARGET_HOST", "8.8.8.8")

DEFAULT_TOP_PROCESSES_LIMIT = 10
MAX_TOP_PROCESSES_LIMIT = 50

# How many applications are uploaded per sample, busiest first. A typical
# desktop runs 150-250 user applications; the cap exists so one unusual
# machine cannot produce enormous telemetry documents.
DEFAULT_APPLICATIONS_LIMIT = 200
MAX_APPLICATIONS_LIMIT = 500

DEFAULT_CONFIG = {
    # Only metrics this platform actually supports — on Linux there is no
    # Remote Desktop Connections entry at all.
    "enabled_metrics": {key: True for key in metric_catalog.SUPPORTED_METRIC_KEYS},
    # 60s for a fresh install. A full sample carries every running
    # application with its own metrics (~35 KB); at a 5s interval that is
    # ~585 MB per device per day, which fills an Atlas free tier in under a
    # day. Existing installs keep whatever is already in config.json.
    "collection_interval": 60,
    "server_url": ENV_SERVER_URL,
    "webhook_url": "http://localhost:5000",
    "top_processes_limit": DEFAULT_TOP_PROCESSES_LIMIT,
    "applications_limit": DEFAULT_APPLICATIONS_LIMIT,
    # The deployed agent is meant to run unattended: opening it starts
    # collection, so the end user only has to run the executable.
    "auto_start": True,
    # Relaunch at login. Off by default — it writes a persistence entry to
    # the OS, which should be a deliberate choice, not a side effect of
    # opening the app once.
    "start_with_os": False,
    # Consumed once during first-run enrollment, then cleared. Never a
    # long-lived credential and never the device token.
    "enrollment_code": "",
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


def get_top_processes_limit() -> int:
    """How many processes to upload per cycle. Bounded so a hand-edited
    config cannot produce enormous telemetry documents."""
    try:
        value = int(load_config().get("top_processes_limit", DEFAULT_TOP_PROCESSES_LIMIT))
    except (TypeError, ValueError):
        return DEFAULT_TOP_PROCESSES_LIMIT
    return max(1, min(value, MAX_TOP_PROCESSES_LIMIT))


def get_applications_limit() -> int:
    """How many applications to upload per sample. Bounded so a hand-edited
    config cannot produce enormous telemetry documents."""
    try:
        value = int(load_config().get("applications_limit", DEFAULT_APPLICATIONS_LIMIT))
    except (TypeError, ValueError):
        return DEFAULT_APPLICATIONS_LIMIT
    return max(1, min(value, MAX_APPLICATIONS_LIMIT))


def get_enrollment_code() -> str:
    """One-time code used to enroll this device.

    Taken from config.json first (so it can be entered in the UI) and then
    from .env. It is consumed once during enrollment; it is not a long-lived
    credential and is never written to logs.
    """
    stored = load_config().get("enrollment_code", "")
    return (stored or ENV_ENROLLMENT_CODE or "").strip()


def set_enrollment_code(code: str) -> None:
    cfg = load_config()
    cfg["enrollment_code"] = (code or "").strip()
    save_config(cfg)


def clear_enrollment_code() -> None:
    """Drop the code once it has been redeemed — it is single-use."""
    cfg = load_config()
    if cfg.get("enrollment_code"):
        cfg["enrollment_code"] = ""
        save_config(cfg)


def get_device_token() -> str:
    """Token from the OS keystore, falling back to .env on first run."""
    return secure_store.load_token() or ENV_DEVICE_TOKEN


def set_device_token(token: str) -> None:
    secure_store.save_token(token)


def validate_device_token(token: str) -> str:
    """Return "" if the token is usable, else a human-readable reason.

    An empty token previously produced the header `Authorization: Bearer `,
    which httpx rejects outright with "Illegal header value b'Bearer '" —
    an opaque error that looks like a bug rather than missing configuration.
    The token value itself is never included in the returned message.
    """
    if not token or not token.strip():
        return "DEVICE_TOKEN is not set — add it to .env or Settings"
    if token != token.strip():
        return "DEVICE_TOKEN has leading or trailing whitespace"
    try:
        token.encode("ascii")
    except UnicodeEncodeError:
        return "DEVICE_TOKEN contains non-ASCII characters"
    if any(ch in token for ch in "\r\n\t") or any(ord(ch) < 32 for ch in token):
        return "DEVICE_TOKEN contains control characters"
    return ""


__all__ = [
    "BASE_DIR",
    "CONFIG_PATH",
    "DATA_DIR",
    "DEFAULT_CONFIG",
    "IS_FROZEN",
    "PING_TARGET_HOST",
    "WEBHOOK_AUTH_TOKEN",
    "get_device_token",
    "get_top_processes_limit",
    "load_config",
    "save_config",
    "set_device_token",
    "validate_device_token",
]
