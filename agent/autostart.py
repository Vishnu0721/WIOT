"""Relaunch the agent when the machine comes back.

Deliberately per-user, not system-wide: it needs no administrator rights and
is removable by the same user who enabled it.

**Windows tries Task Scheduler first and falls back to the Run key.** Both
trigger at interactive logon, which is the right trigger for an application
that owns a tray icon — a task configured to run "whether or not the user is
logged on" would start in session 0, where it has no desktop and its tray
icon would be invisible.

Which one you actually get depends on how the agent was installed, and the
distinction matters:

  * **Run under administrator rights** (an MSI, or an enterprise deployment
    tool) and the scheduled task is created. It is the better mechanism: it
    supports a startup delay, so the agent is not fighting the logon storm
    and the network stack is up before it tries to enroll, and it supports
    restart-on-failure, which a Run key cannot express at all.
  * **Run as an ordinary user** — the normal case for someone who just
    double-clicked the executable — and `schtasks /SC ONLOGON` is refused
    with "Access is denied", because Windows requires elevation to create a
    logon-triggered task. The Run key is then what actually runs the agent,
    and it needs no special rights at all.

So the fallback is not an edge case; for a per-user install it is the
expected path, and an access-denied from schtasks is normal rather than a
fault. The one thing a Run key genuinely cannot do is notice that a user (or
an OEM tuning tool) switched it off in Task Manager's Startup tab.

    Windows   Task Scheduler task "wIoT Agent" when elevated,
              otherwise HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
    Linux     ~/.config/autostart/wiot-agent.desktop

This only makes sense for a packaged build — pointing a login entry at a
source checkout's python.exe would break the moment the checkout moves — so
`is_supported()` is False when running from source.
"""

import os
import platform
import subprocess
import sys
from pathlib import Path

from logger import get_logger

logger = get_logger()

APP_NAME = "wIoT Agent"
TASK_NAME = "wIoT Agent"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
IS_WINDOWS = platform.system() == "Windows"
IS_FROZEN = getattr(sys, "frozen", False)

# Flag the launcher passes so an automatic start is silent. See main.py.
BACKGROUND_FLAG = "--background"

# Wait before starting at logon (mm:ss as schtasks wants it). Long enough for
# the desktop and the network to settle; short enough that telemetry resumes
# while the user is still sitting down.
LOGON_DELAY = "0000:30"

# Windows hides the console window of a helper process; without this a
# packaged build flashes a black box on screen every time it calls schtasks.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def is_supported() -> bool:
    """Only a packaged executable has a stable path worth registering."""
    return IS_FROZEN and platform.system() in ("Windows", "Linux")


def _executable() -> str:
    return str(Path(sys.executable).resolve())


def _launch_command() -> str:
    """The exact command line the OS should run.

    Quoted because the install path routinely contains spaces, and carrying
    BACKGROUND_FLAG so an automatic start does not throw a window at someone
    who was just logging in to check their email.
    """
    return f'"{_executable()}" {BACKGROUND_FLAG}'


def _desktop_entry_path() -> Path:
    base = Path(os.getenv("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    return base / "autostart" / "wiot-agent.desktop"


def _run(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=30,
                          creationflags=_NO_WINDOW)


# -- Windows: Task Scheduler --

def _task_exists() -> bool:
    try:
        return _run(["schtasks", "/Query", "/TN", TASK_NAME]).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _create_task() -> tuple[bool, str]:
    """Create the logon task.

    No /RU: for an ONLOGON trigger schtasks defaults to the creating user and
    runs in their interactive session, which is what a tray application needs
    and avoids being asked to store a password. /RL LIMITED keeps it at
    normal privilege — the agent does not need administrator rights to
    collect telemetry, and quietly granting them to a background process
    would be a much bigger change than "start it at logon".
    """
    argv = [
        "schtasks", "/Create",
        "/TN", TASK_NAME,
        "/TR", _launch_command(),
        "/SC", "ONLOGON",
        "/RL", "LIMITED",
        "/DELAY", LOGON_DELAY,
        "/F",
    ]
    try:
        result = _run(argv)
    except FileNotFoundError:
        return False, "schtasks is not available on this system"
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"schtasks failed: {e}"

    if result.returncode == 0:
        return True, "Registered a scheduled task to start the agent at sign-in"
    return False, (result.stderr or result.stdout or "schtasks refused the task").strip()[:300]


def _delete_task() -> tuple[bool, str]:
    try:
        result = _run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"schtasks failed: {e}"
    if result.returncode == 0:
        return True, "Removed the scheduled task"
    return False, (result.stderr or result.stdout or "").strip()[:300]


# -- Windows: Run key fallback --

def _run_key_value() -> str | None:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return value or None
    except (FileNotFoundError, OSError):
        return None


def _create_run_key() -> tuple[bool, str]:
    try:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _launch_command())
        return True, "Registered a login entry to start the agent at sign-in"
    except OSError as e:
        return False, f"Could not write the login entry: {e}"


def _delete_run_key() -> tuple[bool, str]:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, APP_NAME)
        return True, "Removed the login entry"
    except FileNotFoundError:
        return True, "Was not registered as a login entry"
    except OSError as e:
        return False, f"Could not remove the login entry: {e}"


# -- public API --

def method() -> str:
    """Which mechanism is currently registered: task | run_key | desktop | none."""
    if not is_supported():
        return "none"
    if IS_WINDOWS:
        if _task_exists():
            return "task"
        if _run_key_value():
            return "run_key"
        return "none"
    return "desktop" if _desktop_entry_path().exists() else "none"


def is_enabled() -> bool:
    return method() != "none"


def enable() -> tuple[bool, str]:
    if not is_supported():
        return False, "Start at login is only available for the packaged agent"

    if IS_WINDOWS:
        ok, message = _create_task()
        if ok:
            # Belt and braces would mean two launches at logon, so clear the
            # fallback whenever the primary mechanism took.
            _delete_run_key()
            return True, message

        # Access-denied here is the ordinary outcome for a non-elevated
        # install, not a problem to alarm anyone about; the Run key below is
        # the intended mechanism in that case.
        expected = "access is denied" in message.lower()
        logger.log(
            "INFO" if expected else "WARNING",
            "Start at login",
            ("Creating a scheduled task needs administrator rights; "
             "using a login entry instead") if expected
            else f"Task Scheduler unavailable: {message}",
        )
        ok, fallback_message = _create_run_key()
        if ok:
            return True, fallback_message
        return False, f"{message}; {fallback_message}"

    entry = _desktop_entry_path()
    try:
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_NAME}\n"
            f"Exec={_launch_command()}\n"
            "X-GNOME-Autostart-enabled=true\n"
            # Give the session a moment to finish coming up before the agent
            # starts reaching for the network.
            "X-GNOME-Autostart-Delay=30\n"
            "NoDisplay=false\n",
            encoding="utf-8",
        )
        return True, "The agent will start when you log in"
    except OSError as e:
        return False, f"Could not write the autostart entry: {e}"


def disable() -> tuple[bool, str]:
    if IS_WINDOWS:
        # Remove both, whichever happens to be present.
        messages = []
        if _task_exists():
            ok, message = _delete_task()
            if not ok:
                return False, message
            messages.append(message)
        if _run_key_value():
            ok, message = _delete_run_key()
            if not ok:
                return False, message
            messages.append(message)
        return True, "; ".join(messages) or "Was not registered to start at sign-in"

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
