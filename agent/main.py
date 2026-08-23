"""Entry point for the wIoT OS-Level Agent.

Run from the project root with:  python agent/main.py

The agent is a background service with a window attached, not a window that
happens to collect telemetry: closing the window hides it to the system tray
while collection, the webhook listener and command execution carry on.

Two ways it starts:

  * A person runs it. The window opens, and if `auto_start` is set it begins
    collecting straight away.
  * Windows runs it at logon, passing --background. No window appears; the
    agent goes straight to the tray, and it resumes collecting only if it
    was running when the machine went down (local_db.should_auto_resume()).
    Someone who deliberately stopped the agent before shutting down does not
    find it collecting again after a reboot.
"""

import sys
from pathlib import Path

# Allow `python agent/main.py` and a PyInstaller one-file build to resolve the
# sibling agent modules identically.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon  # noqa: E402

import autostart  # noqa: E402
import local_db  # noqa: E402
import single_instance  # noqa: E402
from gui import MainWindow  # noqa: E402
from runtime import get_runtime  # noqa: E402
from single_instance import SingleInstance  # noqa: E402

# Accepted spellings of "you were started by the OS, be quiet about it".
BACKGROUND_FLAGS = {"--background", "--silent", "--minimized", "/background"}


def started_in_background(argv: list[str]) -> bool:
    return any(arg.lower() in BACKGROUND_FLAGS for arg in argv[1:])


def main() -> None:
    background = started_in_background(sys.argv)
    app = QApplication(sys.argv)
    app.setApplicationName("wIoT OS Agent")
    app.setOrganizationName("wIoT")

    # Another copy already running? Ask it to show its window and exit, so a
    # device never ends up with two telemetry loops or two webhook servers.
    if SingleInstance.notify_existing():
        print("wIoT Agent is already running — raising the existing window.")
        return

    guard = SingleInstance()
    if not guard.listen():
        from logger import get_logger

        get_logger().log(
            "WARNING",
            "Single-instance protection unavailable",
            single_instance.UNAVAILABLE_REASON or "could not claim the instance lock",
        )

    # The window is closed to tray, so Qt must not quit when it disappears.
    app.setQuitOnLastWindowClosed(False)

    runtime = get_runtime()
    window = MainWindow(runtime)
    guard.activated.connect(window.show_from_tray)

    tray_available = QSystemTrayIcon.isSystemTrayAvailable()
    if not tray_available:
        # Without a tray there is no way back to a hidden window, so closing
        # must really quit.
        window.tray_available = False
        if not background:
            # A modal box during an automatic logon start would be exactly
            # the intrusion --background exists to avoid, so it is only
            # shown to someone who launched the agent themselves.
            QMessageBox.information(
                window,
                "System tray unavailable",
                "No system tray was detected, so closing the window will stop the agent.",
            )

    if background and tray_available:
        # Straight to the tray: no window, no focus stolen, nothing on the
        # taskbar. Without a tray to hide in, showing the window is the only
        # way the agent is reachable at all, so fall through and show it.
        from logger import get_logger

        get_logger().log("INFO", "Started in background mode",
                         "Launched by the OS; running without a window")
    else:
        window.show()

    # Whether to begin collecting. Two different questions depending on who
    # started the agent:
    #   * a person ran it   -> honour the auto_start preference
    #   * the OS ran it     -> resume only if it was running when the machine
    #                          went down, so an explicit Stop survives a reboot
    if background:
        if local_db.should_auto_resume():
            QTimer.singleShot(400, window.start_agent_automatically)
        else:
            from logger import get_logger

            get_logger().log("INFO", "Not resuming automatically",
                             "The agent was stopped deliberately before the last shutdown")
    elif runtime.cfg.get("auto_start", True):
        # Deferred so the window is painted first — enrollment makes a
        # network call, and the user should see "Registering…" rather than a
        # frozen window.
        QTimer.singleShot(400, window.start_agent_automatically)

    autostart.apply(bool(runtime.cfg.get("start_with_os", False)))

    exit_code = app.exec()
    runtime.shutdown()
    guard.close()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
