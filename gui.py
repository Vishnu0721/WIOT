"""PySide6 UI for the wIoT OS-Level Agent.

This module is purely presentational — it renders state and forwards user
actions to config.py / collector.py / webhook.py. No telemetry collection,
command execution, or validation logic lives here.
"""

import html
import re
from datetime import datetime

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QObject,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import collector
import config
import icons
import webhook
from logger import get_logger

APP_VERSION = "1.0.0"

# --- Palette ---------------------------------------------------------------
BG = "#0b1120"
CARD = "#111c31"
TILE = "#0e1728"
BORDER = "#1e2c45"
TEXT = "#e8edf5"
MUTED = "#8b98ad"
DIM = "#64748b"
BLUE = "#2563eb"
BLUE_HI = "#3b82f6"
GREEN = "#22c55e"
RED = "#ef4444"
AMBER = "#f59e0b"
PURPLE = "#a855f7"
SKY = "#38bdf8"
SLATE = "#94a3b8"

# key -> (label, icon name, accent colour)
METRICS = {
    "cpu_utilization": ("CPU Utilization", "cpu", BLUE_HI),
    "memory_utilization": ("Memory Utilization", "memory", SLATE),
    "running_threads": ("Running Threads", "threads", GREEN),
    "running_applications": ("Running Applications", "apps", PURPLE),
    "network_response_time": ("Network Response Time", "network", SKY),
    "remote_desktop_connections": ("Remote Desktop Connections", "monitor", AMBER),
}

_URL_RE = re.compile(r"(https?://[^\s<>\"]+)")


def _rgba(hex_color: str, alpha: float) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


QSS = f"""
/* Only the window shells paint the page background. A universal
   background rule would make every child QLabel punch an opaque
   rectangle through the card it sits on. */
QWidget {{
    color: {TEXT};
    font-family: 'Segoe UI', 'Inter', sans-serif;
    font-size: 13px;
}}
QMainWindow, QWidget#root, QWidget#content {{
    background-color: {BG};
}}
QLabel {{ background-color: transparent; }}
QFrame#card {{
    background-color: {CARD};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QFrame#tile {{
    background-color: {TILE};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#titleBar, QFrame#statusBar {{
    background-color: {BG};
    border: none;
}}
QFrame#statusBar {{
    border-top: 1px solid {BORDER};
}}
QLabel#appName {{ font-size: 15px; font-weight: 600; }}
QLabel#cardTitle {{ font-size: 16px; font-weight: 600; }}
QLabel#fieldLabel {{ color: {MUTED}; font-size: 12px; }}
QLabel#fieldValue {{ font-size: 14px; font-weight: 600; }}
QLabel#hint {{ color: {DIM}; font-size: 11px; }}
QLabel#bigStatus {{ font-size: 22px; font-weight: 700; }}
QLabel#link {{ color: {BLUE_HI}; font-size: 13px; }}
QLabel#logTime {{ color: {MUTED}; font-size: 12px; }}
QLabel#logText {{ font-size: 12px; }}

QPushButton {{
    background-color: {TILE};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton:hover:!disabled {{ background-color: #16233a; }}
QPushButton:disabled {{ color: #46536a; border-color: #172236; }}
QPushButton#primary {{
    background-color: {BLUE};
    border: 1px solid {BLUE};
    color: #ffffff;
}}
QPushButton#primary:hover:!disabled {{ background-color: {BLUE_HI}; border-color: {BLUE_HI}; }}
QPushButton#primary:disabled {{ background-color: #1b2a47; border-color: #1b2a47; color: #5b6b86; }}
QPushButton#ghost {{
    background-color: transparent;
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 5px 12px;
    font-weight: 500;
    color: {MUTED};
}}
QPushButton#ghost:hover {{ color: {TEXT}; background-color: {TILE}; }}
QPushButton#iconBtn {{
    background-color: transparent;
    border: none;
    border-radius: 6px;
    padding: 4px;
}}
QPushButton#iconBtn:hover {{ background-color: {TILE}; }}
QPushButton#winBtn {{
    background-color: transparent;
    border: none;
    border-radius: 6px;
    padding: 6px;
}}
QPushButton#winBtn:hover {{ background-color: #1b2a44; }}
QPushButton#winClose:hover {{ background-color: {RED}; }}

QLineEdit, QSpinBox {{
    background-color: {TILE};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 9px 12px;
    font-size: 13px;
    selection-background-color: {BLUE};
}}
QLineEdit:focus, QSpinBox:focus {{ border: 1px solid {BLUE_HI}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 18px; background: transparent; border: none; }}

QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2b3a54; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #3a4d6d; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
"""


class Dot(QWidget):
    """Small filled status circle."""

    def __init__(self, color: str = GREEN, size: int = 10, parent=None):
        super().__init__(parent)
        self._color = color
        self._size = size
        self.setFixedSize(size, size)

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self._color))
        painter.drawEllipse(0, 0, self._size, self._size)
        painter.end()


class ToggleSwitch(QAbstractButton):
    """Compact animated on/off switch (PySide6 has no built-in one)."""

    TRACK_W, TRACK_H, KNOB, PAD = 44, 24, 18, 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(self.TRACK_W, self.TRACK_H)
        self._offset = self.PAD
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(150)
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
        # Snap to the correct end without animating on first paint.
        self._offset = self._on_pos() if self.isChecked() else self.PAD
        super().showEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(GREEN) if self.isChecked() else QColor("#2b3a54"))
        painter.drawRoundedRect(0, 0, self.TRACK_W, self.TRACK_H, self.TRACK_H / 2, self.TRACK_H / 2)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(int(self._offset), self.PAD, self.KNOB, self.KNOB)
        painter.end()


class NoScrollSpinBox(QSpinBox):
    """Spin box that ignores the wheel until it is focused.

    Without this, merely scrolling the mouse over the window silently
    changes the collection interval and persists it to config.json.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, event) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class IconButton(QPushButton):
    def __init__(self, name: str, size: int, color: str, tooltip: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("iconBtn")
        self.setCursor(Qt.PointingHandCursor)
        self.setIcon(icons.icon(name, size, color))
        self.setIconSize(QSize(size, size))
        self.setFixedSize(size + 12, size + 12)
        if tooltip:
            self.setToolTip(tooltip)


class TitleBar(QFrame):
    """Custom frameless-window title bar with drag and window controls."""

    def __init__(self, window: QMainWindow):
        super().__init__()
        self.setObjectName("titleBar")
        self.setFixedHeight(46)
        self._window = window
        self._drag_offset = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 8, 0)
        layout.setSpacing(10)

        logo = QLabel()
        logo.setPixmap(icons.pixmap("shield", 20, BLUE_HI))
        layout.addWidget(logo)

        name = QLabel("wIoT Agent")
        name.setObjectName("appName")
        layout.addWidget(name)
        layout.addStretch()

        for icon_name, obj_name, slot in (
            ("minimize", "winBtn", self._window.showMinimized),
            ("maximize", "winBtn", self._toggle_max),
            ("close", "winClose", self._window.close),
        ):
            btn = QPushButton()
            btn.setObjectName(obj_name)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(icons.icon(icon_name, 16, MUTED))
            btn.setFixedSize(34, 30)
            btn.clicked.connect(slot)
            layout.addWidget(btn)

    def _toggle_max(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and not self._window.isMaximized():
            self._drag_offset = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset and event.buttons() & Qt.LeftButton:
            self._window.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None

    def mouseDoubleClickEvent(self, event) -> None:
        self._toggle_max()


class Card(QFrame):
    """Rounded panel with a title row that callers may add controls to."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(18, 13, 18, 15)
        self._layout.setSpacing(11)

        self.header = QHBoxLayout()
        label = QLabel(title)
        label.setObjectName("cardTitle")
        self.header.addWidget(label)
        self.header.addStretch()
        self._layout.addLayout(self.header)

    def body(self) -> QVBoxLayout:
        return self._layout


class MetricTile(QFrame):
    """One metric row: tinted icon, name, and an on/off switch."""

    toggled = Signal(str, bool)

    def __init__(self, key: str, label: str, icon_name: str, color: str, checked: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("tile")
        self.key = key

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(11)

        badge = QLabel()
        badge.setPixmap(icons.pixmap(icon_name, 17, color))
        badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(32, 32)
        badge.setStyleSheet(f"background-color: {_rgba(color, 0.14)}; border-radius: 9px;")
        layout.addWidget(badge)

        layout.addWidget(QLabel(label))
        layout.addStretch()

        self.switch = ToggleSwitch()
        self.switch.setChecked(checked)
        self.switch.toggled.connect(lambda on: self.toggled.emit(self.key, on))
        layout.addWidget(self.switch)


class ActivityLog(QScrollArea):
    """Scrolling list of timestamped events with a coloured severity dot."""

    MAX_ROWS = 200
    LEVEL_COLORS = {"ERROR": RED, "WARNING": AMBER, "INFO": GREEN}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._container = QWidget()
        self._rows = QVBoxLayout(self._container)
        self._rows.setContentsMargins(0, 0, 6, 0)
        self._rows.setSpacing(9)
        self._rows.addStretch()
        self.setWidget(self._container)

    def append(self, timestamp: datetime, level: str, event: str, message: str) -> None:
        scrollbar = self.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum() - 6

        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        dot = Dot(self._color_for(level, event), 8)
        holder = QVBoxLayout()
        holder.setContentsMargins(0, 4, 0, 0)
        holder.addWidget(dot)
        holder.addStretch()
        layout.addLayout(holder)

        time_label = QLabel(timestamp.strftime("%I:%M:%S %p").lstrip("0"))
        time_label.setObjectName("logTime")
        time_label.setFixedWidth(84)
        time_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        layout.addWidget(time_label)

        text = QLabel(self._render(event, message))
        text.setObjectName("logText")
        text.setTextFormat(Qt.RichText)
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        layout.addWidget(text, 1)

        self._rows.insertWidget(self._rows.count() - 1, row)
        self._trim()

        if at_bottom:
            QTimer.singleShot(0, lambda: scrollbar.setValue(scrollbar.maximum()))

    def clear(self) -> None:
        while self._rows.count() > 1:
            item = self._rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _trim(self) -> None:
        while self._rows.count() - 1 > self.MAX_ROWS:
            item = self._rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _color_for(self, level: str, event: str) -> str:
        if level.upper() in ("ERROR", "WARNING"):
            return self.LEVEL_COLORS[level.upper()]
        return BLUE_HI if "Command" in event else GREEN

    def _render(self, event: str, message: str) -> str:
        text = event
        if message:
            flat = " ".join(message.split())
            if len(flat) > 150:
                flat = flat[:150].rstrip() + "…"
            text = f"{event}: {flat}"
        escaped = html.escape(text)
        return _URL_RE.sub(rf'<span style="color:{BLUE_HI}">\1</span>', escaped)


class SignalBridge(QObject):
    """Marshals events from background threads (collector/webhook/logger)
    onto the Qt GUI thread. Emitting a Signal from any thread is safe;
    Qt automatically queues delivery to the receiver's thread.
    """

    log_line = Signal(object, str, str, str)
    upload_result = Signal(str, bool)
    command_received = Signal(str, str)


def _field(label_text: str, value_text: str, value_color: str = TEXT) -> tuple[QVBoxLayout, QLabel]:
    box = QVBoxLayout()
    box.setSpacing(3)
    label = QLabel(label_text)
    label.setObjectName("fieldLabel")
    value = QLabel(value_text)
    value.setObjectName("fieldValue")
    if value_color != TEXT:
        value.setStyleSheet(f"color: {value_color};")
    box.addWidget(label)
    box.addWidget(value)
    return box, value


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("wIoT Agent")
        self.setWindowFlag(Qt.FramelessWindowHint)
        self._size_to_screen()

        self.bridge = SignalBridge()
        self.bridge.log_line.connect(self._append_log)
        self.bridge.upload_result.connect(self._on_upload_result)
        self.bridge.command_received.connect(self._on_command_received)

        self.logger = get_logger()
        self.logger.subscribe(self._on_log_event)

        self.cfg = config.load_config()
        self.collector = collector.TelemetryCollector(on_upload=self._handle_upload)
        self.webhook = webhook.WebhookServer(on_event=self._handle_webhook_event)

        self._build_ui()

        self.logger.log("INFO", "Application started")
        self.logger.log("INFO", "Configuration loaded", config.CONFIG_PATH.name)
        self._start_webhook(self.cfg["webhook_url"])

    # ---------------------------------------------------------------- UI --

    def _size_to_screen(self) -> None:
        """Pick a comfortable size that still fits the user's desktop.

        The preferred size assumes a roomy display; on a smaller (or heavily
        DPI-scaled) desktop the logical work area can be well under that, so
        clamp to the available geometry rather than opening off-screen.
        """
        preferred_w, preferred_h = 1200, 760
        floor_w, floor_h = 980, 640

        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.setMinimumSize(floor_w, floor_h)
            self.resize(preferred_w, preferred_h)
            return

        available = screen.availableGeometry()
        width = min(preferred_w, available.width() - 40)
        height = min(preferred_h, available.height() - 40)

        self.setMinimumSize(min(floor_w, width), min(floor_h, height))
        self.resize(width, height)
        self.move(
            available.x() + (available.width() - width) // 2,
            available.y() + (available.height() - height) // 2,
        )

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("root")
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(TitleBar(self))

        content = QWidget()
        content.setObjectName("content")
        columns = QHBoxLayout(content)
        columns.setContentsMargins(16, 10, 16, 12)
        columns.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(self._build_status_card())
        left.addWidget(self._build_metrics_card())
        left.addWidget(self._build_interval_card())
        left.addStretch()

        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(self._build_webhook_card())
        right.addWidget(self._build_log_card(), 1)

        columns.addLayout(left, 55)
        columns.addLayout(right, 45)
        outer.addWidget(content, 1)

        outer.addWidget(self._build_status_bar())

        self.setCentralWidget(central)
        self.setStyleSheet(QSS)

    def _build_status_card(self) -> Card:
        card = Card("Agent Status")
        body = card.body()

        row = QHBoxLayout()
        row.setSpacing(24)

        state_col = QVBoxLayout()
        state_col.setSpacing(14)

        state_row = QHBoxLayout()
        state_row.setSpacing(10)
        self.status_dot = Dot(RED, 12)
        state_row.addWidget(self.status_dot)
        self.lbl_status = QLabel("Stopped")
        self.lbl_status.setObjectName("bigStatus")
        self.lbl_status.setStyleSheet(f"color: {RED};")
        state_row.addWidget(self.lbl_status)
        state_row.addStretch()
        state_col.addLayout(state_row)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.btn_start = QPushButton("  Start Agent")
        self.btn_start.setObjectName("primary")
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.btn_start.setIcon(icons.icon("play", 13, "#ffffff"))
        self.btn_start.clicked.connect(self._on_start_agent)

        self.btn_stop = QPushButton("  Stop Agent")
        self.btn_stop.setCursor(Qt.PointingHandCursor)
        self.btn_stop.setIcon(icons.icon("stop", 13, TEXT))
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._on_stop_agent)

        buttons.addWidget(self.btn_start)
        buttons.addWidget(self.btn_stop)
        buttons.addStretch()
        state_col.addLayout(buttons)
        state_col.addStretch()
        row.addLayout(state_col, 1)

        info_col = QVBoxLayout()
        info_col.setSpacing(14)
        device_box, _ = _field("Device Name", config.get_device_name())
        upload_box, self.lbl_last_upload = _field("Last Upload", "Never")
        info_col.addLayout(device_box)
        info_col.addLayout(upload_box)
        info_col.addStretch()
        row.addLayout(info_col, 1)

        shield = QLabel()
        shield.setPixmap(icons.pixmap("shield", 38, GREEN))
        shield.setAlignment(Qt.AlignCenter)
        shield.setFixedSize(72, 72)
        shield.setStyleSheet(
            f"background-color: {_rgba(GREEN, 0.10)};"
            f"border: 1px solid {_rgba(GREEN, 0.35)}; border-radius: 20px;"
        )
        row.addWidget(shield, 0, Qt.AlignTop)

        body.addLayout(row)
        return card

    def _build_metrics_card(self) -> Card:
        card = Card("Metrics to Track")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        self.metric_tiles: dict[str, MetricTile] = {}
        for index, (key, (label, icon_name, color)) in enumerate(METRICS.items()):
            tile = MetricTile(key, label, icon_name, color, self.cfg["enabled_metrics"].get(key, True))
            tile.toggled.connect(self._on_metric_toggled)
            self.metric_tiles[key] = tile
            grid.addWidget(tile, index % 3, index // 3)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        card.body().addLayout(grid)
        return card

    def _build_interval_card(self) -> Card:
        card = Card("Collection Interval")
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(QLabel("Collect every"))

        self.spin_interval = NoScrollSpinBox()
        self.spin_interval.setRange(1, 3600)
        self.spin_interval.setValue(self.cfg["collection_interval"])
        self.spin_interval.setFixedWidth(110)
        self.spin_interval.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.spin_interval.valueChanged.connect(self._on_interval_changed)
        row.addWidget(self.spin_interval)
        row.addWidget(QLabel("seconds"))
        row.addStretch()

        clock = QLabel()
        clock.setPixmap(icons.pixmap("clock", 24, BLUE_HI))
        clock.setAlignment(Qt.AlignCenter)
        clock.setFixedSize(50, 50)
        clock.setStyleSheet(
            f"background-color: {_rgba(BLUE_HI, 0.10)};"
            f"border: 1px solid {_rgba(BLUE_HI, 0.35)}; border-radius: 16px;"
        )
        row.addWidget(clock)

        body = card.body()
        body.addLayout(row)
        hint = QLabel("Changes are applied immediately.")
        hint.setObjectName("hint")
        body.addWidget(hint)
        return card

    def _build_webhook_card(self) -> Card:
        card = Card("Webhook Listener")
        body = card.body()
        body.setSpacing(10)

        url_label = QLabel("Webhook URL")
        url_label.setObjectName("fieldLabel")
        body.addWidget(url_label)

        self.edit_webhook_url = QLineEdit(self.cfg["webhook_url"])
        self.edit_webhook_url.setPlaceholderText("http://localhost:5000")
        self.edit_webhook_url.editingFinished.connect(self._on_webhook_url_changed)
        body.addWidget(self.edit_webhook_url)

        hint = QLabel("Example: http://localhost:5000")
        hint.setObjectName("hint")
        body.addWidget(hint)
        body.addSpacing(6)

        status_label = QLabel("Status")
        status_label.setObjectName("fieldLabel")
        body.addWidget(status_label)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.webhook_dot = Dot(RED, 10)
        status_row.addWidget(self.webhook_dot)
        self.lbl_webhook_status = QLabel("Stopped")
        self.lbl_webhook_status.setStyleSheet(f"color: {RED}; font-weight: 600;")
        status_row.addWidget(self.lbl_webhook_status)
        status_row.addStretch()
        body.addLayout(status_row)
        body.addSpacing(6)

        listen_label = QLabel("Listening URL")
        listen_label.setObjectName("fieldLabel")
        body.addWidget(listen_label)

        listen_row = QHBoxLayout()
        listen_row.setSpacing(8)
        self.lbl_listening_url = QLabel("--")
        self.lbl_listening_url.setObjectName("link")
        self.lbl_listening_url.setTextInteractionFlags(Qt.TextSelectableByMouse)
        listen_row.addWidget(self.lbl_listening_url)
        listen_row.addStretch()
        self.btn_copy = IconButton("copy", 16, MUTED, "Copy endpoint URL")
        self.btn_copy.clicked.connect(self._on_copy_url)
        listen_row.addWidget(self.btn_copy)
        body.addLayout(listen_row)
        body.addSpacing(6)

        command_label = QLabel("Last Command")
        command_label.setObjectName("fieldLabel")
        body.addWidget(command_label)

        command_row = QHBoxLayout()
        self.lbl_last_command = QLabel("None")
        self.lbl_last_command.setStyleSheet(f"color: {MUTED}; font-weight: 600;")
        command_row.addWidget(self.lbl_last_command)
        command_row.addStretch()
        self.lbl_last_command_time = QLabel("")
        self.lbl_last_command_time.setObjectName("fieldLabel")
        command_row.addWidget(self.lbl_last_command_time)
        body.addLayout(command_row)

        return card

    def _build_log_card(self) -> Card:
        card = Card("Activity Log")

        clear = QPushButton("  Clear")
        clear.setObjectName("ghost")
        clear.setCursor(Qt.PointingHandCursor)
        clear.setIcon(icons.icon("trash", 14, MUTED))
        clear.clicked.connect(self._on_clear_log)
        card.header.addWidget(clear)

        self.log_view = ActivityLog()
        card.body().addWidget(self.log_view, 1)
        return card

    def _build_status_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("statusBar")
        bar.setFixedHeight(44)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(18, 0, 10, 0)
        layout.setSpacing(10)

        settings = QPushButton("  Settings")
        settings.setObjectName("ghost")
        settings.setCursor(Qt.PointingHandCursor)
        settings.setIcon(icons.icon("gear", 15, MUTED))
        settings.setToolTip("Open the folder holding config.json and agent.log")
        settings.clicked.connect(self._on_open_settings)
        layout.addWidget(settings)
        layout.addStretch()

        version = QLabel(f"v{APP_VERSION}")
        version.setObjectName("hint")
        layout.addWidget(version)

        separator = QLabel("|")
        separator.setObjectName("hint")
        layout.addWidget(separator)

        self.conn_dot = Dot(DIM, 9)
        layout.addWidget(self.conn_dot)
        self.lbl_connection = QLabel("Not connected")
        self.lbl_connection.setObjectName("hint")
        layout.addWidget(self.lbl_connection)

        layout.addWidget(QSizeGrip(bar), 0, Qt.AlignBottom | Qt.AlignRight)
        return bar

    # ---------------------------------------------------------- handlers --

    def _on_start_agent(self) -> None:
        self.collector.start(self.cfg["collection_interval"], self.cfg["enabled_metrics"])
        self._set_agent_running(True)

    def _on_stop_agent(self) -> None:
        self.collector.stop()
        self._set_agent_running(False)
        self._set_connection(DIM, "Not connected")

    def _set_agent_running(self, running: bool) -> None:
        color = GREEN if running else RED
        self.status_dot.set_color(color)
        self.lbl_status.setText("Running" if running else "Stopped")
        self.lbl_status.setStyleSheet(f"color: {color};")
        self.btn_start.setEnabled(not running)
        self.btn_stop.setEnabled(running)

    def _on_metric_toggled(self, key: str, checked: bool) -> None:
        self.cfg["enabled_metrics"][key] = checked
        config.save_config(self.cfg)
        self.collector.configure(self.cfg["collection_interval"], self.cfg["enabled_metrics"])
        self.logger.log("INFO", f"{METRICS[key][0]} {'enabled' if checked else 'disabled'}")

    def _on_interval_changed(self, value: int) -> None:
        self.cfg["collection_interval"] = value
        config.save_config(self.cfg)
        self.collector.configure(value, self.cfg["enabled_metrics"])

    def _on_webhook_url_changed(self) -> None:
        url = self.edit_webhook_url.text().strip()
        if not url or url == self.cfg["webhook_url"]:
            return
        try:
            webhook.parse_webhook_url(url)
        except ValueError as e:
            self.logger.log("ERROR", "Invalid webhook URL", f"{url}: {e}")
            self.edit_webhook_url.setText(self.cfg["webhook_url"])
            return

        self.cfg["webhook_url"] = url
        config.save_config(self.cfg)
        self._start_webhook(url)

    def _start_webhook(self, url: str) -> None:
        self.webhook.start(url)
        self.webhook_dot.set_color(GREEN)
        self.lbl_webhook_status.setText("Listening")
        self.lbl_webhook_status.setStyleSheet(f"color: {GREEN}; font-weight: 600;")
        self.lbl_listening_url.setText(f"http://{self.webhook.host}:{self.webhook.port}/command")

    def _on_copy_url(self) -> None:
        QGuiApplication.clipboard().setText(self.lbl_listening_url.text())
        self.btn_copy.setIcon(icons.icon("copy", 16, GREEN))
        QTimer.singleShot(1200, lambda: self.btn_copy.setIcon(icons.icon("copy", 16, MUTED)))

    def _on_clear_log(self) -> None:
        self.log_view.clear()

    def _on_open_settings(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(config.CONFIG_PATH.parent)))

    def _set_connection(self, color: str, text: str) -> None:
        self.conn_dot.set_color(color)
        self.lbl_connection.setText(text)

    # -- callbacks invoked from background threads: emit signals only --

    def _handle_upload(self, when: datetime, success: bool) -> None:
        self.bridge.upload_result.emit(when.strftime("%I:%M:%S %p").lstrip("0"), success)

    def _handle_webhook_event(self, event_type: str, command: str) -> None:
        if event_type == "command_received":
            self.bridge.command_received.emit(command, datetime.now().strftime("%I:%M:%S %p").lstrip("0"))

    def _on_log_event(self, timestamp: datetime, level: str, event: str, message: str) -> None:
        self.bridge.log_line.emit(timestamp, level, event, message)

    # -- slots on the GUI thread --

    def _on_upload_result(self, when: str, success: bool) -> None:
        if success:
            self.lbl_last_upload.setText(when)
            self._set_connection(GREEN, "Connected to Server")
        else:
            self._set_connection(RED, "Upload failed")

    def _on_command_received(self, command: str, when: str) -> None:
        self.lbl_last_command.setText(command)
        self.lbl_last_command.setStyleSheet(f"color: {GREEN}; font-weight: 600;")
        self.lbl_last_command_time.setText(when)

    def _append_log(self, timestamp: datetime, level: str, event: str, message: str) -> None:
        self.log_view.append(timestamp, level, event, message)

    # ------------------------------------------------------------ misc --

    def closeEvent(self, event) -> None:
        self.collector.stop()
        self.webhook.stop()
        super().closeEvent(event)
