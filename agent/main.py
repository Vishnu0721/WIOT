"""Entry point for the wIoT OS-Level Agent desktop application.

Run from the project root with:  python agent/main.py
"""

import sys
from pathlib import Path

# Allow `python agent/main.py` and a PyInstaller one-file build to resolve the
# sibling agent modules identically.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from gui import MainWindow  # noqa: E402


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("wIoT Agent")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
