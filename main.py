"""Entry point for the wIoT OS-Level Agent desktop application."""

import sys

from PySide6.QtWidgets import QApplication

from gui import MainWindow


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("wIoT Agent")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
