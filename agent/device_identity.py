"""Persistent per-installation device identity.

The device ID is generated exactly once, on first run, and stored outside the
application directory so it survives upgrades and reinstalls of the agent
itself. Hostname and IP address are deliberately NOT used as identity — both
change over the life of a machine and neither is unique across a fleet.

Windows:  %LOCALAPPDATA%\\wIoT\\device_id
Other OS: ~/.local/share/wIoT/device_id
"""

import os
import platform
import socket
import uuid
from pathlib import Path

DEVICE_ID_PREFIX = "WIOT-"
AGENT_VERSION = "1.0.0"


def get_data_dir() -> Path:
    """Per-user directory holding the agent's persistent local state."""
    if platform.system() == "Windows":
        base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "wIoT"
    return Path(os.getenv("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "wIoT"


DATA_DIR = get_data_dir()
DEVICE_ID_PATH = DATA_DIR / "device_id"


def _is_valid(device_id: str) -> bool:
    if not device_id.startswith(DEVICE_ID_PREFIX):
        return False
    try:
        uuid.UUID(device_id[len(DEVICE_ID_PREFIX):])
    except ValueError:
        return False
    return True


def get_device_id() -> str:
    """Return this installation's device ID, generating it on first call.

    Subsequent calls — and subsequent runs of the application — return the
    same value. A corrupt or truncated file is replaced rather than allowed
    to produce a malformed ID.
    """
    try:
        existing = DEVICE_ID_PATH.read_text(encoding="utf-8").strip()
        if _is_valid(existing):
            return existing
    except FileNotFoundError:
        pass
    except OSError as e:
        raise RuntimeError(f"Cannot read device ID at {DEVICE_ID_PATH}: {e}") from e

    device_id = f"{DEVICE_ID_PREFIX}{uuid.uuid4()}"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DEVICE_ID_PATH.write_text(device_id, encoding="utf-8")
    return device_id


def get_hostname() -> str:
    """Hostname is reported as descriptive metadata only, never as identity."""
    return socket.gethostname()


def get_platform() -> str:
    """Coarse platform name sent to the backend registry (e.g. "Windows")."""
    return platform.system() or "Unknown"


def _linux_distro_name() -> str:
    """PRETTY_NAME from /etc/os-release, e.g. "Ubuntu 24.04.1 LTS".

    The kernel release alone ("6.18.33-microsoft-standard-WSL2") is long and
    tells a fleet operator nothing useful about the machine.
    """
    try:
        with open("/etc/os-release", "r", encoding="utf-8") as f:
            for line in f:
                key, _, value = line.partition("=")
                if key == "PRETTY_NAME":
                    return value.strip().strip('"')
    except OSError:
        pass
    return ""


def get_platform_display() -> str:
    """Human-readable platform for the UI, e.g. "Windows 11 Pro",
    "Ubuntu 24.04.1 LTS"."""
    system = platform.system()
    if not system:
        return "Unknown"

    if system == "Linux":
        return _linux_distro_name() or f"Linux {platform.release()}"

    parts = [system, platform.release()]
    if system == "Windows":
        try:
            edition = platform.win32_edition()
        except AttributeError:
            edition = ""
        if edition:
            # "Professional" -> "Pro" reads better in a compact field.
            parts.append("Pro" if edition.lower().startswith("professional") else edition)
    return " ".join(p for p in parts if p)


def get_registration_payload(webhook_url: str = "") -> dict:
    return {
        "device_id": get_device_id(),
        "hostname": get_hostname(),
        "platform": get_platform(),
        "agent_version": AGENT_VERSION,
        "webhook_url": webhook_url,
    }
