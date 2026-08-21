"""Entry point for the wIoT OS-Level Agent.

Run from the project root with:  python agent/main.py

The agent is a background service with a window attached, not a window that
happens to collect telemetry: closing the window hides it to the system tray
while collection, the webhook listener and command execution carry on.
"""

import sys
from pathlib import Path

# Allow `python agent/main.py` and a PyInstaller one-file build to resolve the
# sibling agent modules identically.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon  # noqa: E402

import autostart  # noqa: E402
import single_instance  # noqa: E402
from gui import MainWindow  # noqa: E402
from runtime import get_runtime  # noqa: E402
from single_instance import SingleInstance  # noqa: E402


def main() -> None:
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

    if not QSystemTrayIcon.isSystemTrayAvailable():
        # Without a tray there is no way back to a hidden window, so closing
        # must really quit. Tell the user rather than trapping the agent.
        window.tray_available = False
        QMessageBox.information(
            window,
            "System tray unavailable",
            "No system tray was detected, so closing the window will stop the agent.",
        )

    window.show()

    # A deployed agent should need no interaction beyond running it: enroll
    # (first run only) and begin collecting. Deferred so the window is
    # painted first — enrollment makes a network call, and the user should
    # see "Registering…" rather than a frozen window.
    if runtime.cfg.get("auto_start", True):
        QTimer.singleShot(400, window.start_agent_automatically)

    autostart.apply(bool(runtime.cfg.get("start_with_os", False)))

    exit_code = app.exec()
    runtime.shutdown()
    guard.close()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
