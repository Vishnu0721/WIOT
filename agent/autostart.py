"""Relaunch the agent when the user logs in.

Deliberately per-user, not system-wide: it needs no administrator rights and
is removable by the same user who enabled it.

    Windows   HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
    Linux     ~/.config/autostart/wiot-agent.desktop

This only makes sense for a packaged build — pointing a login entry at a
source checkout's python.exe would break the moment the checkout moves — so
`is_supported()` is False when running from source.
"""

import os
import platform
import sys
from pathlib import Path

from logger import get_logger

logger = get_logger()

APP_NAME = "wIoT Agent"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
IS_WINDOWS = platform.system() == "Windows"
IS_FROZEN = getattr(sys, "frozen", False)


def is_supported() -> bool:
    """Only a packaged executable has a stable path worth registering."""
    return IS_FROZEN and platform.system() in ("Windows", "Linux")


def _executable() -> str:
    return str(Path(sys.executable).resolve())


def _desktop_entry_path() -> Path:
    base = Path(os.getenv("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    return base / "autostart" / "wiot-agent.desktop"


def is_enabled() -> bool:
    if not is_supported():
        return False
    if IS_WINDOWS:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                value, _ = winreg.QueryValueEx(key, APP_NAME)
                return bool(value)
        except (FileNotFoundError, OSError):
            return False
    return _desktop_entry_path().exists()


def enable() -> tuple[bool, str]:
    if not is_supported():
        return False, "Start at login is only available for the packaged agent"

    if IS_WINDOWS:
        try:
            import winreg

            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                # Quoted: the install path routinely contains spaces.
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, f'"{_executable()}"')
            return True, "The agent will start when you sign in"
        except OSError as e:
            return False, f"Could not write the login entry: {e}"

    entry = _desktop_entry_path()
    try:
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_NAME}\n"
            f"Exec=\"{_executable()}\"\n"
            "X-GNOME-Autostart-enabled=true\n"
            "NoDisplay=false\n",
            encoding="utf-8",
        )
        return True, "The agent will start when you log in"
    except OSError as e:
        return False, f"Could not write the autostart entry: {e}"


def disable() -> tuple[bool, str]:
    if IS_WINDOWS:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, APP_NAME)
            return True, "The agent will no longer start at sign-in"
        except FileNotFoundError:
            return True, "Was not registered to start at sign-in"
        except OSError as e:
            return False, f"Could not remove the login entry: {e}"

    entry = _desktop_entry_path()
    try:
        entry.unlink(missing_ok=True)
        return True, "The agent will no longer start at login"
    except OSError as e:
        return False, f"Could not remove the autostart entry: {e}"


def apply(enabled: bool) -> None:
    """Make the OS match the stored preference. Never raises: failing to
    register a login entry must not stop the agent from running now."""
    if not is_supported():
        return
    if enabled == is_enabled():
        return

    ok, message = enable() if enabled else disable()
    logger.log("INFO" if ok else "WARNING", "Start at login", message)
