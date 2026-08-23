"""PySide6 UI for the wIoT OS Agent — deliberately minimal.

One pane: metric toggles, collection interval, webhook URL, an output log and
Start/Stop. Everything an end user needs for day-to-day operation and nothing
else.

Configuration that is touched once (server URL, startup behaviour) and
identity details live behind the tray menu, so the window itself stays small.

This module is purely presentational: it renders state and forwards actions
to the runtime. No collection, HTTP, command execution or validation logic
lives here, and nothing that could block runs on the GUI thread.
"""

import html
import threading
from datetime import datetime

from PySide6.QtCore import Property, QEasingCurve, QObject, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

import autostart
import device_identity
import enrollment
import icons
import metric_catalog
import secure_store
import telemetry_client
import webhook
from logger import get_logger

# --- Palette ---------------------------------------------------------------
BG = "#ffffff"
BORDER = "#d8dde5"
DIVIDER = "#e8ebf0"
TEXT = "#1a1a1a"
MUTED = "#6b7280"
BLUE = "#1e6fe8"
GREEN = "#12872f"
RED = "#d32f2f"
AMBER = "#b26a00"

# Display order and wording for the toggle list.
METRIC_ROW_LABELS = {
    "cpu_utilization": "CPU Utilization",
    "memory_utilization": "Memory Utilization",
    "running_applications": "Running Applications",
    "running_threads": "Running Threads",
    "network_response_time": "Network Response Time",
    "top_processes": "Top Processes",
    "remote_desktop_connections": "RDP Sessions (Windows Only)",
}

INTERVAL_PRESETS = (5, 10, 15, 30, 60, 300)

QSS = f"""
QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: 'Segoe UI', 'Inter', 'Ubuntu', 'Cantarell', 'DejaVu Sans', sans-serif;
    font-size: 14px;
}}
QLabel#section {{ font-size: 15px; font-weight: 700; }}
QLabel#metric {{ font-size: 14px; }}
QLabel#status {{ font-size: 12px; font-weight: 600; }}
QLabel#hint {{ color: {MUTED}; font-size: 11px; }}
QFrame#divider {{ background-color: {DIVIDER}; max-height: 1px; border: none; }}

QLineEdit, QComboBox {{
    background-color: {BG};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 10px 12px;
    font-size: 14px;
    selection-background-color: {BLUE};
    selection-color: #ffffff;
}}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {BLUE}; }}
QComboBox::drop-down {{ border: none; width: 30px; }}
QComboBox QAbstractItemView {{
    background-color: {BG};
    border: 1px solid {BORDER};
    selection-background-color: #eaf1ff;
    selection-color: {BLUE};
    outline: none;
}}

QPlainTextEdit {{
    background-color: {BG};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 8px;
    font-size: 13px;
}}

QPushButton {{
    background-color: {BG};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 8px 16px;
    font-size: 14px;
}}
QPushButton:hover:!disabled {{ background-color: #f4f6f9; }}
QPushButton:disabled {{ color: #b0b6be; border-color: {DIVIDER}; }}

QPushButton#start {{
    border: 2px solid {GREEN};
    border-radius: 8px;
    color: {GREEN};
    font-size: 15px;
    font-weight: 700;
    padding: 16px 20px;
}}
QPushButton#start:hover:!disabled {{ background-color: #f1faf3; }}
QPushButton#start:disabled {{ border-color: #bfd9c6; color: #9dbfa6; }}

QPushButton#stop {{
    border: 2px solid {RED};
    border-radius: 8px;
    color: {RED};
    font-size: 15px;
    font-weight: 700;
    padding: 16px 20px;
}}
QPushButton#stop:hover:!disabled {{ background-color: #fdf3f3; }}
QPushButton#stop:disabled {{ border-color: #eec4c4; color: #d9a3a3; }}

QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #cbd2dc; border-radius: 4px; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
"""


class ToggleSwitch(QAbstractButton):
    """Simple on/off switch (PySide6 has no built-in one)."""

    TRACK_W, TRACK_H, KNOB, PAD = 52, 28, 22, 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(self.TRACK_W, self.TRACK_H)
        self._offset = self.PAD
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(130)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def _on_pos(self) -> int:
        return self.TRACK_W - self.KNOB - self.PAD

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(self._on_pos() if checked else self.PAD)
        self._anim.start()

    def _get_offset(self) -> int:
        return self._offset

    def _set_offset(self, value: int) -> None:
        self._offset = value
        self.update()

    offset = Property(int, _get_offset, _set_offset)

    def showEvent(self, event) -> None:
        self._offset = self._on_pos() if self.isChecked() else self.PAD
        super().showEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(BLUE) if self.isChecked() else QColor("#c9cfd8"))
        painter.drawRoundedRect(0, 0, self.TRACK_W, self.TRACK_H, self.TRACK_H / 2, self.TRACK_H / 2)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(int(self._offset), self.PAD, self.KNOB, self.KNOB)
        painter.end()


class NoScrollComboBox(QComboBox):
    """Ignores the wheel unless focused.

    Otherwise scrolling anywhere near the dropdown silently walks through the
    presets and persists each one — the collection interval changes without
    the user ever opening the list.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, event) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class SettingsDialog(QDialog):
    """Server URL and startup behaviour — set once, so kept out of the main
    window to keep it minimal. Reached from the tray menu."""

    def __init__(self, server_url: str, start_with_os: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("wIoT Agent — Settings")
        self.setMinimumWidth(460)
        self.setStyleSheet(QSS)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        server_label = QLabel("Server URL")
        server_label.setObjectName("section")
        layout.addWidget(server_label)
        self.edit_url = QLineEdit(server_url)
        self.edit_url.setPlaceholderText("http://localhost:8000")
        layout.addWidget(self.edit_url)

        # Never shows the token itself — only whether one exists.
        if enrollment.is_enrolled():
            where = "Windows DPAPI" if secure_store.is_encrypted() else "an owner-only file"
            note = f"This device is enrolled. Its token is stored in {where} and is never displayed."
        else:
            note = ("Not enrolled yet. The agent enrolls itself with the server the first "
                    "time it starts and stores its own token — nothing to enter here.")
        hint = QLabel(note)
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        layout.addSpacing(4)
        identity = QLabel(f"Device ID: {device_identity.get_device_id()}")
        identity.setObjectName("hint")
        identity.setTextInteractionFlags(Qt.TextSelectableByMouse)
        identity.setWordWrap(True)
        layout.addWidget(identity)

        layout.addSpacing(8)
        startup_row = QHBoxLayout()
        startup_label = QLabel("Start automatically when I sign in")
        startup_row.addWidget(startup_label)
        startup_row.addStretch()
        self.toggle_startup = ToggleSwitch()
        self.toggle_startup.setChecked(start_with_os)
        self.toggle_startup.setEnabled(autostart.is_supported())
        startup_row.addWidget(self.toggle_startup)
        layout.addLayout(startup_row)
        if not autostart.is_supported():
            unsupported = QLabel("Available in the packaged agent only.")
            unsupported.setObjectName("hint")
            layout.addWidget(unsupported)

        layout.addSpacing(8)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, bool]:
        return self.edit_url.text().strip(), self.toggle_startup.isChecked()


class SignalBridge(QObject):
    """Marshals events from background threads onto the Qt GUI thread.
    Emitting a Signal from any thread is safe; Qt queues delivery."""

    log_line = Signal(object, str, str, str)
    status_changed = Signal(str)
    state_changed = Signal(bool)
    # Emitted when a start/stop that was moved off the GUI thread completes.
    transition_done = Signal(str, bool)


class MainWindow(QMainWindow):
    # Runtime lifecycle -> (label, colour).
    STATUS_DISPLAY = {
        "stopped": ("Stopped", MUTED),
        "starting": ("Starting…", AMBER),
        "stopping": ("Stopping…", AMBER),
        "registering": ("Registering…", AMBER),
        "syncing": ("Syncing…", BLUE),
        "connected": ("Connected", GREEN),
        "offline": ("Offline", AMBER),
        "error": ("Error", RED),
    }

    def __init__(self, runtime):
        super().__init__()
        self.setWindowTitle("wIoT Agent")

        # The runtime is injected, not created here: this window is a view
        # over a background service that outlives it.
        self.runtime = runtime
        self.tray_available = True
        self._exiting = False
        # "" | "start" | "stop" — a transition in flight on a worker thread.
        self._transition = ""

        self.bridge = SignalBridge()
        self.bridge.log_line.connect(self._append_log)
        self.bridge.status_changed.connect(self._apply_status)
        self.bridge.state_changed.connect(self._set_running)
        self.bridge.transition_done.connect(self._on_transition_done)

        self.logger = get_logger()
        self.logger.subscribe(self._on_log_event)

        self.cfg = runtime.cfg

        self._build_ui()
        self._build_tray()
        self._size_to_screen()

        runtime.subscribe(self._on_runtime_event)

        self.logger.log("INFO", "Application started")
        self._refresh_from_runtime()

    # ---------------------------------------------------------------- UI --

    def _size_to_screen(self) -> None:
        """Fit the natural layout, clamped to the desktop work area so the
        window never opens taller than the screen on a scaled display."""
        self.setMinimumWidth(560)
        preferred = self.sizeHint()
        width, height = max(700, preferred.width()), preferred.height()

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            width = min(width, available.width() - 60)
            height = min(height, available.height() - 60)
            self.resize(width, height)
            self.move(
                available.x() + (available.width() - width) // 2,
                available.y() + (available.height() - height) // 2,
            )
        else:
            self.resize(width, height)

    def _build_ui(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(10)

        # -- metrics --
        layout.addWidget(self._section("Metrics"))
        self.metric_toggles: dict[str, ToggleSwitch] = {}
        for key, label in METRIC_ROW_LABELS.items():
            if key not in metric_catalog.METRIC_LABELS:
                continue  # unsupported on this platform (e.g. RDP on Linux)
            row = QHBoxLayout()
            row.setContentsMargins(12, 0, 0, 0)
            name = QLabel(label)
            name.setObjectName("metric")
            row.addWidget(name)
            row.addStretch()

            toggle = ToggleSwitch()
            toggle.setChecked(self.cfg["enabled_metrics"].get(key, True))
            toggle.toggled.connect(lambda on, k=key: self._on_metric_toggled(k, on))
            self.metric_toggles[key] = toggle
            row.addWidget(toggle)
            layout.addLayout(row)

        layout.addSpacing(6)
        layout.addWidget(self._divider())
        layout.addSpacing(2)

        # -- interval --
        layout.addWidget(self._section("Collection Interval"))
        self.combo_interval = NoScrollComboBox()
        self.combo_interval.setCursor(Qt.PointingHandCursor)
        current = int(self.cfg["collection_interval"])
        # Populate with signals blocked so building the list cannot look like
        # the user changing the interval.
        self.combo_interval.blockSignals(True)
        for seconds in sorted({*INTERVAL_PRESETS, current}):
            self.combo_interval.addItem(f"{seconds} seconds", seconds)
        index = self.combo_interval.findData(current)
        self.combo_interval.setCurrentIndex(index if index >= 0 else 0)
        self.combo_interval.blockSignals(False)
        self.combo_interval.currentIndexChanged.connect(self._on_interval_changed)
        layout.addWidget(self.combo_interval)

        layout.addSpacing(6)

        # -- webhook --
        layout.addWidget(self._section("Webhook URL"))
        self.edit_webhook_url = QLineEdit(self.cfg["webhook_url"])
        self.edit_webhook_url.setPlaceholderText("http://localhost:5000")
        self.edit_webhook_url.editingFinished.connect(self._on_save_webhook)
        layout.addWidget(self.edit_webhook_url)

        layout.addSpacing(6)

        # -- output --
        header = QHBoxLayout()
        header.addWidget(self._section("Output"))
        header.addStretch()
        self.lbl_status = QLabel()
        self.lbl_status.setObjectName("status")
        header.addWidget(self.lbl_status)
        layout.addLayout(header)

        output_row = QHBoxLayout()
        output_row.setSpacing(10)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(500)
        self.log_view.setFixedHeight(96)
        output_row.addWidget(self.log_view, 1)

        clear = QPushButton("Clear")
        clear.setCursor(Qt.PointingHandCursor)
        clear.clicked.connect(self.log_view.clear)
        output_row.addWidget(clear, 0, Qt.AlignTop)
        layout.addLayout(output_row)

        layout.addSpacing(10)

        # -- start / stop --
        buttons = QHBoxLayout()
        buttons.setSpacing(14)
        self.btn_start = QPushButton("  START AGENT")
        self.btn_start.setObjectName("start")
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.btn_start.setIcon(icons.icon("play", 14, GREEN))
        self.btn_start.clicked.connect(self._on_start)

        self.btn_stop = QPushButton("  STOP AGENT")
        self.btn_stop.setObjectName("stop")
        self.btn_stop.setCursor(Qt.PointingHandCursor)
        self.btn_stop.setIcon(icons.icon("stop", 14, RED))
        self.btn_stop.clicked.connect(self._on_stop)

        buttons.addWidget(self.btn_start)
        buttons.addWidget(self.btn_stop)
        layout.addLayout(buttons)

        self.setCentralWidget(central)
        self.setStyleSheet(QSS)

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("section")
        return label

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("divider")
        line.setFrameShape(QFrame.HLine)
        line.setFixedHeight(1)
        return line

    # ------------------------------------------------- tray / lifetime --

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(icons.icon("network", 32, BLUE))
        self.tray.setToolTip("wIoT Agent")

        menu = QMenu()
        self.act_open = menu.addAction("Open wIoT Agent")
        self.act_open.triggered.connect(self.show_from_tray)
        menu.addSeparator()
        self.act_start = menu.addAction("Start Agent")
        self.act_start.triggered.connect(self._on_start)
        self.act_stop = menu.addAction("Stop Agent")
        self.act_stop.triggered.connect(self._on_stop)
        menu.addSeparator()
        self.act_settings = menu.addAction("Settings…")
        self.act_settings.triggered.connect(self._open_settings)
        self.act_copy_id = menu.addAction("Copy Device ID")
        self.act_copy_id.triggered.connect(self._copy_device_id)
        menu.addSeparator()
        self.act_exit = menu.addAction("Exit")
        self.act_exit.triggered.connect(self._tray_exit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_from_tray()

    def show_from_tray(self) -> None:
        """Reattach to the running agent and show its current state."""
        self._refresh_from_runtime()
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _copy_device_id(self) -> None:
        QGuiApplication.clipboard().setText(device_identity.get_device_id())
        self.logger.log("INFO", "Device ID copied to clipboard")

    def _open_settings(self) -> None:
        dialog = SettingsDialog(
            self.cfg["server_url"], bool(self.cfg.get("start_with_os", False)), self
        )
        if dialog.exec() != QDialog.Accepted:
            return

        url, start_with_os = dialog.values()
        try:
            url = telemetry_client.validate_server_url(url)
        except ValueError as e:
            self.logger.log("ERROR", "Server URL not saved", str(e))
            return

        self.cfg["server_url"] = url
        self.cfg["start_with_os"] = start_with_os
        self.runtime.apply_config(self.cfg)
        autostart.apply(start_with_os)
        self.logger.log("INFO", "Settings saved", url)

    def _tray_exit(self) -> None:
        if self.runtime.is_running:
            answer = QMessageBox.question(
                self,
                "Exit wIoT Agent",
                "The agent is still collecting telemetry.\n\n"
                "Exit and stop the agent completely?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        self._exiting = True
        self.runtime.stop()
        self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        """Closing the window hides it; it never stops the agent.

        Only Stop Agent or tray Exit end background work. Without a system
        tray there would be no way back, so there the close must really quit.
        """
        if self._exiting or not self.tray_available:
            self.logger.log(
                "INFO", "Closing wIoT Agent",
                "exiting" if self._exiting else "no system tray available",
            )
            self.runtime.unsubscribe(self._on_runtime_event)
            self.logger.unsubscribe(self._on_log_event)
            self.runtime.shutdown()
            super().closeEvent(event)
            return

        event.ignore()
        self.hide()
        if self.runtime.is_running:
            self.logger.log("INFO", "Running in background", "GUI closed to system tray")
            self.tray.showMessage(
                "wIoT Agent",
                "Still running in the background. Telemetry and webhook remain active.",
                QSystemTrayIcon.Information,
                4000,
            )

    # ---------------------------------------------------------- handlers --

    def start_agent_automatically(self) -> None:
        """Begin collecting without the user clicking anything.

        Used at launch for the deployed agent. Silent when it cannot start —
        the reason is already in the Output log and the status label.
        """
        if self.runtime.is_running:
            return
        self.logger.log("INFO", "Starting automatically")
        self._on_start()

    def _run_off_thread(self, kind: str, work) -> None:
        """Run one blocking runtime transition without freezing the window.

        Both start and stop join background threads — the collector can be
        mid-scan, the webhook has a uvicorn server to wind down, the command
        channel a socket to close, and enrollment a network round trip. Doing
        that on the GUI thread stops the window painting, which Windows shows
        as a greyed-out "Not Responding" pane: the application looks like it
        has hung when it is simply working.

        The button state is the user's feedback instead. Both buttons are
        disabled for the duration, so the transition also cannot be started
        twice or reversed halfway through.
        """
        self._transition = kind
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.act_start.setEnabled(False)
        self.act_stop.setEnabled(False)
        self._apply_status("starting" if kind == "start" else "stopping")

        def _worker():
            try:
                ok = bool(work())
            except Exception as e:  # noqa: BLE001 - must not kill the thread silently
                self.logger.log("ERROR", f"Agent {kind} failed", f"{type(e).__name__}: {e}")
                ok = False
            # Queued across threads by Qt; the slot runs on the GUI thread.
            self.bridge.transition_done.emit(kind, ok)

        threading.Thread(target=_worker, name=f"wiot-gui-{kind}", daemon=True).start()

    def _on_start(self) -> None:
        if self.runtime.is_running or self._transition:
            return
        self._run_off_thread("start", self.runtime.start)

    def _on_stop(self) -> None:
        if self._transition:
            return
        self._run_off_thread("stop", self.runtime.stop)

    def _on_transition_done(self, kind: str, ok: bool) -> None:
        """Back on the GUI thread once the transition has finished."""
        self._transition = ""
        if kind == "start":
            self._set_running(ok or self.runtime.is_running)
        else:
            self._set_running(False)
            # stop() reports False when it was already idle, which is not a
            # failure; the runtime's own status event has the real state.
            self._apply_status(self.runtime.status)

    def _set_running(self, running: bool) -> None:
        self.btn_start.setEnabled(not running)
        self.btn_stop.setEnabled(running)
        self.act_start.setEnabled(not running)
        self.act_stop.setEnabled(running)
        self.tray.setToolTip(f"wIoT Agent — {'running' if running else 'stopped'}")
        # Focus would otherwise land on the button whose meaning just flipped,
        # where a stray Space/Enter would undo the action.
        self.setFocus(Qt.OtherFocusReason)

    def _apply_status(self, status: str) -> None:
        text, colour = self.STATUS_DISPLAY.get(status, ("Stopped", MUTED))
        self.lbl_status.setText(text)
        self.lbl_status.setStyleSheet(f"color: {colour};")

    def _on_metric_toggled(self, key: str, checked: bool) -> None:
        self.cfg["enabled_metrics"][key] = checked
        self.runtime.apply_config(self.cfg)
        self.logger.log("INFO", f"{METRIC_ROW_LABELS[key]} {'enabled' if checked else 'disabled'}")

    def _on_interval_changed(self, _index: int) -> None:
        value = int(self.combo_interval.currentData())
        self.cfg["collection_interval"] = value
        self.runtime.apply_config(self.cfg)
        self.logger.log("INFO", f"Collection interval set to {value} seconds")

    def _on_save_webhook(self) -> None:
        url = self.edit_webhook_url.text().strip()
        if url == self.cfg["webhook_url"]:
            return
        try:
            webhook.parse_webhook_url(url)
        except ValueError as e:
            self.logger.log("ERROR", "Invalid webhook URL", f"{url}: {e}")
            self.edit_webhook_url.setText(self.cfg["webhook_url"])
            return

        self.cfg["webhook_url"] = url
        self.runtime.apply_config(self.cfg)
        if self.runtime.is_running:
            # The listener belongs to the agent, not this window: only rebind
            # when the agent is actually running.
            self.runtime.start_webhook(url)
        self.logger.log("INFO", "Webhook URL saved", url)

    # -- state synchronisation --

    def _refresh_from_runtime(self) -> None:
        """Render current state — called on build and whenever the window is
        reopened from the tray, so it never shows stale information."""
        self._set_running(self.runtime.is_running)
        self._apply_status(self.runtime.status)

    # -- callbacks from background threads: emit queued signals only --

    def _on_runtime_event(self, event: str, payload: dict) -> None:
        if event == "status":
            self.bridge.status_changed.emit(payload["status"])
        elif event == "state":
            self.bridge.state_changed.emit(payload["running"])
        elif event == "enrollment" and not payload["ok"]:
            self.bridge.status_changed.emit("error")

    def _on_log_event(self, timestamp: datetime, level: str, event: str, message: str) -> None:
        self.bridge.log_line.emit(timestamp, level, event, message)

    # -- slots on the GUI thread --

    def _append_log(self, timestamp: datetime, level: str, event: str, message: str) -> None:
        colour = {"ERROR": RED, "WARNING": AMBER}.get(level.upper(), TEXT)
        text = f"[{timestamp.strftime('%H:%M:%S')}] {event}"
        if message:
            flat = " ".join(message.split())
            if len(flat) > 140:
                flat = flat[:140].rstrip() + "…"
            text += f" — {flat}"

        bar = self.log_view.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        # Escaped: log text can contain command output with markup characters.
        self.log_view.appendHtml(f'<span style="color:{colour}">{html.escape(text)}</span>')
        if at_bottom:
            QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))
