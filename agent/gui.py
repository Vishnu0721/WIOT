"""PySide6 UI for the wIoT OS-Level Agent.

Sidebar navigation over a stack of pages: Dashboard, Metrics, Commands,
Activity Log, Settings, About.

This module is purely presentational. It renders state and forwards user
actions to config / collector / webhook. No metric collection, HTTP calls,
command execution, or validation logic lives here, and everything that could
block runs on a background thread so the window stays responsive.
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
    Signal,
)
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QFrame,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
import device_identity
import guardrails
import icons
import metric_catalog
import secure_store
import telemetry_client
import webhook
from logger import get_logger

APP_VERSION = device_identity.AGENT_VERSION

# --- Palette ---------------------------------------------------------------
BG = "#f5f7fa"
CARD = "#ffffff"
SIDEBAR = "#ffffff"
BORDER = "#e5e9f0"
DIVIDER = "#eef1f6"
TITLEBAR = "#fbfcfd"
TEXT = "#111827"
MUTED = "#6b7280"
DIM = "#9ca3af"
BLUE = "#2563eb"
BLUE_HOVER = "#1d4fd7"
BLUE_SOFT = "#eaf1ff"
GREEN = "#16a34a"
GREEN_DOT = "#22c55e"
RED = "#dc2626"
AMBER = "#f97316"
PURPLE = "#8b5cf6"
PINK = "#ec4899"

# metric key -> (icon, accent) for tiles and toggle rows
METRIC_STYLE = {
    "cpu_utilization": ("cpu", BLUE),
    "memory_utilization": ("memory", GREEN),
    "running_threads": ("threads", PURPLE),
    "running_applications": ("apps", AMBER),
    "network_response_time": ("network", BLUE),
    "remote_desktop_connections": ("monitor", PINK),
    "top_processes": ("terminal", PURPLE),
}

# Short captions for the overview tiles.
OVERVIEW_TITLES = {
    "cpu_utilization": "CPU",
    "memory_utilization": "Memory",
    "running_threads": "Threads",
    "running_applications": "Applications",
    "network_response_time": "Network",
    "remote_desktop_connections": "RDP",
    "top_processes": "Processes",
}

METRICS = {
    key: (label, *METRIC_STYLE[key]) for key, label in metric_catalog.METRIC_LABELS.items()
}

INTERVAL_PRESETS = (5, 10, 15, 30, 60, 300)

_URL_RE = re.compile(r"(https?://[^\s<>\"]+)")


def _rgba(hex_color: str, alpha: float) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


QSS = f"""
/* Only the window shells paint the page background. A universal background
   rule would make every child QLabel punch an opaque rectangle through the
   card it sits on. */
QWidget {{
    color: {TEXT};
    font-family: 'Segoe UI', 'Inter', 'Ubuntu', 'Cantarell', 'DejaVu Sans', sans-serif;
    font-size: 13px;
}}
QMainWindow, QWidget#root, QWidget#page {{ background-color: {BG}; }}
QLabel {{ background-color: transparent; }}

QFrame#card {{ background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#tile {{ background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 10px; }}
QFrame#sidebar {{ background-color: {SIDEBAR}; border-right: 1px solid {BORDER}; }}
QFrame#titleBar {{ background-color: {TITLEBAR}; border-bottom: 1px solid {BORDER}; }}
QFrame#infoCard {{ background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 10px; }}

QLabel#appName {{ font-size: 14px; font-weight: 600; }}
QLabel#brand {{ font-size: 27px; font-weight: 800; color: {BLUE}; letter-spacing: 1px; }}
QLabel#brandSub {{ font-size: 11px; font-weight: 600; color: {MUTED}; letter-spacing: 3px; }}
QLabel#cardTitle {{ font-size: 15px; font-weight: 600; }}
QLabel#pageTitle {{ font-size: 19px; font-weight: 700; }}
QLabel#fieldLabel {{ color: {MUTED}; font-size: 11px; }}
QLabel#value {{ font-size: 13px; font-weight: 600; }}
QLabel#hint {{ color: {DIM}; font-size: 11px; }}
QLabel#link {{ color: {BLUE}; font-size: 12px; font-weight: 600; }}
QLabel#statusValue {{ font-size: 13px; font-weight: 700; }}
QLabel#tileName {{ font-size: 12px; font-weight: 600; color: {TEXT}; }}
QLabel#tileSub {{ font-size: 11px; color: {MUTED}; }}
QLabel#logTime {{ color: {MUTED}; font-size: 12px; }}
QLabel#logText {{ font-size: 12px; }}
QLabel#badge {{
    background-color: {BLUE}; color: #ffffff; font-size: 11px; font-weight: 700;
    border-radius: 8px; padding: 3px 9px;
}}

QPushButton {{
    background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 8px 14px; font-size: 13px; font-weight: 500;
}}
QPushButton:hover:!disabled {{ background-color: #f2f5f9; }}
QPushButton:disabled {{ color: {DIM}; background-color: #f7f8fa; }}
QPushButton#primary {{
    background-color: {BLUE}; border: 1px solid {BLUE}; color: #ffffff; font-weight: 600;
}}
QPushButton#primary:hover:!disabled {{ background-color: {BLUE_HOVER}; border-color: {BLUE_HOVER}; }}
QPushButton#primary:disabled {{ background-color: #aec4f2; border-color: #aec4f2; color: #ffffff; }}
QPushButton#danger {{
    background-color: {CARD}; border: 1px solid #f0b4b4; color: {RED}; font-weight: 600;
}}
QPushButton#danger:hover {{ background-color: #fdf1f1; }}
QPushButton#ghost {{
    background-color: transparent; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 6px 12px; color: {MUTED};
}}
QPushButton#ghost:hover {{ color: {TEXT}; background-color: #f2f5f9; }}
QPushButton#iconBtn {{ background-color: transparent; border: none; border-radius: 6px; padding: 3px; }}
QPushButton#iconBtn:hover {{ background-color: #eef1f6; }}
QPushButton#iconBox {{
    background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px;
}}
QPushButton#iconBox:hover {{ background-color: #f2f5f9; }}
QPushButton#winBtn {{ background-color: transparent; border: none; border-radius: 6px; }}
QPushButton#winBtn:hover {{ background-color: #e6eaf1; }}
QPushButton#winClose:hover {{ background-color: {RED}; }}

QPushButton#nav {{
    background-color: transparent; border: none; border-radius: 9px;
    padding: 8px 12px; text-align: left; font-size: 13px; font-weight: 500; color: {MUTED};
}}
QPushButton#nav:hover {{ background-color: #f2f5f9; color: {TEXT}; }}
QPushButton#navActive {{
    background-color: {BLUE_SOFT}; border: none; border-radius: 9px;
    padding: 8px 12px; text-align: left; font-size: 13px; font-weight: 600; color: {BLUE};
}}

QLineEdit, QComboBox {{
    background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 8px 11px; font-size: 13px;
    selection-background-color: {BLUE}; selection-color: #ffffff;
}}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {BLUE}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background-color: {CARD}; border: 1px solid {BORDER};
    selection-background-color: {BLUE_SOFT}; selection-color: {BLUE}; outline: none;
}}

QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #cbd2dc; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: #adb6c2; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}

"""


# --------------------------------------------------------------- widgets --

class Dot(QWidget):
    def __init__(self, color: str = GREEN_DOT, size: int = 9, parent=None):
        super().__init__(parent)
        self._color, self._size = color, size
        self.setFixedSize(size, size)

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._color))
        p.drawEllipse(0, 0, self._size, self._size)
        p.end()


class ToggleSwitch(QAbstractButton):
    """Compact animated on/off switch (PySide6 has no built-in one)."""

    TRACK_W, TRACK_H, KNOB, PAD = 40, 22, 16, 3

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
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(BLUE) if self.isChecked() else QColor("#cbd2dc"))
        p.drawRoundedRect(0, 0, self.TRACK_W, self.TRACK_H, self.TRACK_H / 2, self.TRACK_H / 2)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(int(self._offset), self.PAD, self.KNOB, self.KNOB)
        p.end()


class IconButton(QPushButton):
    def __init__(self, name, size, color, tooltip="", style="iconBtn", parent=None):
        super().__init__(parent)
        self.setObjectName(style)
        self.setCursor(Qt.PointingHandCursor)
        self._name, self._size = name, size
        self.setIcon(icons.icon(name, size, color))
        self.setIconSize(QSize(size, size))
        pad = 12 if style == "iconBtn" else 18
        self.setFixedSize(size + pad, size + pad)
        if tooltip:
            self.setToolTip(tooltip)

    def flash(self, color: str, revert_to: str, ms: int = 1200) -> None:
        self.setIcon(icons.icon(self._name, self._size, color))
        QTimer.singleShot(ms, lambda: self.setIcon(icons.icon(self._name, self._size, revert_to)))


class Card(QFrame):
    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(18, 14, 18, 16)
        self._layout.setSpacing(12)
        self.header = None
        if title:
            self.header = QHBoxLayout()
            label = QLabel(title)
            label.setObjectName("cardTitle")
            self.header.addWidget(label)
            self.header.addStretch()
            self._layout.addLayout(self.header)

    def body(self) -> QVBoxLayout:
        return self._layout


class OverviewTile(QFrame):
    """One System Overview tile: tinted icon, caption, big value, sub-label."""

    def __init__(self, name: str, icon_name: str, color: str, parent=None):
        super().__init__(parent)
        self.setObjectName("tile")
        self.color = color

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 14, 12, 14)
        layout.setSpacing(7)
        layout.setAlignment(Qt.AlignHCenter)

        badge = QLabel()
        badge.setPixmap(icons.pixmap(icon_name, 22, color))
        badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(44, 44)
        badge.setStyleSheet(f"background-color: {_rgba(color, 0.12)}; border-radius: 11px;")
        layout.addWidget(badge, 0, Qt.AlignHCenter)

        caption = QLabel(name)
        caption.setObjectName("tileName")
        caption.setAlignment(Qt.AlignCenter)
        layout.addWidget(caption)

        self.value = QLabel("--")
        self.value.setAlignment(Qt.AlignCenter)
        self.value.setStyleSheet(f"color: {color}; font-size: 23px; font-weight: 700;")
        layout.addWidget(self.value)

        self.sub = QLabel("")
        self.sub.setObjectName("tileSub")
        self.sub.setAlignment(Qt.AlignCenter)
        self.sub.setWordWrap(True)
        layout.addWidget(self.sub)

    def set_value(self, value: str, unit: str = "", sub: str = "") -> None:
        if unit:
            self.value.setText(
                f'<span style="font-size:23px;font-weight:700">{html.escape(value)}</span>'
                f'<span style="font-size:12px;font-weight:600"> {html.escape(unit)}</span>'
            )
        else:
            self.value.setText(html.escape(value))
        self.sub.setText(sub)


class ActivityLog(QScrollArea):
    """Scrolling list of timestamped events with a coloured severity dot."""

    MAX_ROWS = 300

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._container = QWidget()
        self._rows = QVBoxLayout(self._container)
        self._rows.setContentsMargins(0, 0, 6, 0)
        self._rows.setSpacing(0)
        self._rows.addStretch()
        self.setWidget(self._container)

    def append(self, timestamp: datetime, level: str, event: str, message: str) -> None:
        bar = self.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 6

        row = QWidget()
        row.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        row.setStyleSheet(f"border-bottom: 1px solid {DIVIDER};")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(2, 9, 2, 9)
        layout.setSpacing(12)

        holder = QVBoxLayout()
        holder.setContentsMargins(0, 3, 0, 0)
        holder.addWidget(Dot(self._color_for(level, event), 8))
        holder.addStretch()
        layout.addLayout(holder)

        time_label = QLabel(timestamp.strftime("%H:%M:%S"))
        time_label.setObjectName("logTime")
        time_label.setFixedWidth(66)
        time_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        layout.addWidget(time_label)

        text = QLabel(self._render(event, message))
        text.setObjectName("logText")
        text.setTextFormat(Qt.RichText)
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        layout.addWidget(text, 1)

        self._rows.insertWidget(self._rows.count() - 1, row)
        self._trim()
        if at_bottom:
            QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))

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
        upper = level.upper()
        if upper == "ERROR":
            return RED
        if upper == "WARNING":
            return AMBER
        if "Command" in event:
            return BLUE
        return GREEN_DOT

    def _render(self, event: str, message: str) -> str:
        text = event
        if message:
            flat = " ".join(message.split())
            if len(flat) > 150:
                flat = flat[:150].rstrip() + "…"
            text = f"{event} — {flat}"
        escaped = html.escape(text)
        return _URL_RE.sub(rf'<span style="color:{BLUE}">\1</span>', escaped)


class TitleBar(QFrame):
    """Custom frameless-window title bar with drag and window controls."""

    def __init__(self, window: QMainWindow):
        super().__init__()
        self.setObjectName("titleBar")
        self.setFixedHeight(44)
        self._window = window
        self._drag_offset = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(9)

        logo = QLabel()
        logo.setPixmap(icons.pixmap("network", 17, BLUE))
        logo.setAlignment(Qt.AlignCenter)
        logo.setFixedSize(24, 24)
        logo.setStyleSheet(f"background-color: {_rgba(BLUE, 0.12)}; border-radius: 12px;")
        layout.addWidget(logo)

        name = QLabel("wIoT OS Agent")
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
            btn.setIcon(icons.icon(icon_name, 15, MUTED))
            btn.setFixedSize(32, 28)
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


class SignalBridge(QObject):
    """Marshals events from background threads (collector / webhook / logger)
    onto the Qt GUI thread. Emitting a Signal from any thread is safe; Qt
    queues delivery to the receiver's thread."""

    log_line = Signal(object, str, str, str)
    upload_result = Signal(object, bool, str)
    registered = Signal(bool, str)
    command_received = Signal(str, str)
    sample = Signal(dict)


def _field(label_text: str, value_text: str, value_object="value") -> tuple[QVBoxLayout, QLabel]:
    box = QVBoxLayout()
    box.setSpacing(2)
    label = QLabel(label_text)
    label.setObjectName("fieldLabel")
    value = QLabel(value_text)
    value.setObjectName(value_object)
    value.setTextInteractionFlags(Qt.TextSelectableByMouse)
    box.addWidget(label)
    box.addWidget(value)
    return box, value


def _human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit in ("GB", "TB") else f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


# ------------------------------------------------------------ main window --

class MainWindow(QMainWindow):
    NAV = (
        ("Dashboard", "home"),
        ("Metrics", "chart"),
        ("Commands", "terminal"),
        ("Activity Log", "file"),
        ("Settings", "gear"),
        ("About", "info"),
    )

    def __init__(self, runtime):
        super().__init__()
        self.setWindowTitle("wIoT OS Agent")
        self.setWindowFlag(Qt.FramelessWindowHint)
        self._size_to_screen()

        # The runtime is injected, not created here: this window is a view
        # over a background service that outlives it.
        self.runtime = runtime
        self.collector = runtime.collector
        self.webhook = runtime.webhook
        self.tray_available = True
        self._exiting = False

        self.bridge = SignalBridge()
        self.bridge.log_line.connect(self._append_log)
        self.bridge.upload_result.connect(self._on_upload_result)
        self.bridge.registered.connect(self._on_registered)
        self.bridge.command_received.connect(self._on_command_received)
        self.bridge.sample.connect(self._on_sample)

        self.logger = get_logger()
        self.logger.subscribe(self._on_log_event)

        self.cfg = runtime.cfg
        self.device_id = device_identity.get_device_id()
        self._last_upload: datetime | None = runtime.last_upload_at

        self._build_ui()
        self._build_tray()

        runtime.subscribe(self._on_runtime_event)

        self.logger.log("INFO", "Application started")
        self.logger.log("INFO", "Configuration loaded")

        # The webhook belongs to the agent, not the window: it starts with
        # the agent and is not touched by opening or closing the GUI.
        self._refresh_from_runtime()

        # One timer drives uptime, queue depth and upload counters. Polling a
        # few integers once a second is cheaper and simpler than signalling
        # every counter change from the collector thread.
        self._ticker = QTimer(self)
        self._ticker.timeout.connect(self._refresh_runtime_stats)
        self._ticker.start(1000)

    # ---------------------------------------------------------------- UI --

    def _size_to_screen(self) -> None:
        """Clamp to the desktop work area: the preferred size assumes a roomy
        display, but a small or heavily DPI-scaled desktop has far less
        logical room and the window would otherwise open off-screen."""
        preferred_w, preferred_h = 1280, 820
        floor_w, floor_h = 1020, 660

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

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_sidebar())

        self.pages = QStackedWidget()
        self.pages.setObjectName("page")
        self.pages.addWidget(self._build_dashboard_page())
        self.pages.addWidget(self._build_metrics_page())
        self.pages.addWidget(self._build_commands_page())
        self.pages.addWidget(self._build_activity_page())
        self.pages.addWidget(self._build_settings_page())
        self.pages.addWidget(self._build_about_page())
        body.addWidget(self.pages, 1)

        outer.addLayout(body, 1)
        self.setCentralWidget(central)
        self.setStyleSheet(QSS)
        self._select_page(0)

    # -- sidebar --

    def _build_sidebar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("sidebar")
        bar.setFixedWidth(232)

        layout = QVBoxLayout(bar)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(9)

        brand = QVBoxLayout()
        brand.setSpacing(1)
        mark = QLabel()
        mark.setPixmap(icons.pixmap("network", 30, BLUE))
        mark.setAlignment(Qt.AlignCenter)
        brand.addWidget(mark)
        name = QLabel("wIoT")
        name.setObjectName("brand")
        name.setAlignment(Qt.AlignCenter)
        brand.addWidget(name)
        sub = QLabel("OS AGENT")
        sub.setObjectName("brandSub")
        sub.setAlignment(Qt.AlignCenter)
        brand.addWidget(sub)
        layout.addLayout(brand)
        layout.addSpacing(2)

        self.nav_buttons: list[QPushButton] = []
        for index, (label, icon_name) in enumerate(self.NAV):
            btn = QPushButton(f"  {label}")
            btn.setObjectName("nav")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(icons.icon(icon_name, 17, MUTED))
            btn.setIconSize(QSize(17, 17))
            btn.clicked.connect(lambda _=False, i=index: self._select_page(i))
            self.nav_buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch()
        layout.addWidget(self._build_sidebar_info())
        return bar

    def _build_sidebar_info(self) -> QFrame:
        card = QFrame()
        card.setObjectName("infoCard")
        # Fixed vertical sizing: this card must never be the widget the layout
        # steals space from, or the version/uptime lines get cut off.
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(13, 10, 13, 10)
        layout.setSpacing(6)

        id_label = QLabel("Device ID")
        id_label.setObjectName("fieldLabel")
        layout.addWidget(id_label)

        id_row = QHBoxLayout()
        id_row.setSpacing(4)
        self.lbl_device_id = QLabel(self._short_device_id())
        self.lbl_device_id.setObjectName("link")
        self.lbl_device_id.setToolTip(self.device_id)
        id_row.addWidget(self.lbl_device_id)
        id_row.addStretch()
        self.btn_copy_id = IconButton("copy", 14, MUTED, "Copy full Device ID")
        self.btn_copy_id.clicked.connect(self._on_copy_device_id)
        id_row.addWidget(self.btn_copy_id)
        layout.addLayout(id_row)

        status_label = QLabel("Status")
        status_label.setObjectName("fieldLabel")
        layout.addWidget(status_label)
        status_row = QHBoxLayout()
        status_row.setSpacing(7)
        self.side_dot = Dot(DIM, 9)
        status_row.addWidget(self.side_dot)
        self.side_status = QLabel("Offline")
        self.side_status.setStyleSheet(f"color: {MUTED}; font-weight: 600;")
        status_row.addWidget(self.side_status)
        status_row.addStretch()
        layout.addLayout(status_row)

        server_box, self.side_server = _field("Server", self.cfg["server_url"], "link")
        self.side_server.setWordWrap(True)
        layout.addLayout(server_box)

        version_box, _ = _field("Agent Version", APP_VERSION)
        layout.addLayout(version_box)

        uptime_box, self.side_uptime = _field("Uptime", "0s")
        layout.addLayout(uptime_box)
        return card

    def _short_device_id(self) -> str:
        raw = self.device_id.replace("WIOT-", "").replace("-", "")
        return f"WIOT-{raw[:8]}"

    def _select_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            active = i == index
            btn.setObjectName("navActive" if active else "nav")
            btn.setIcon(icons.icon(self.NAV[i][1], 17, BLUE if active else MUTED))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    # -- dashboard --

    def _build_dashboard_page(self) -> QWidget:
        content = QWidget()
        content.setObjectName("page")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        layout.addWidget(self._build_connection_card())
        layout.addWidget(self._build_overview_card())

        layout.addWidget(self._build_top_apps_card())

        split = QHBoxLayout()
        split.setSpacing(14)
        metrics_card = self._build_enabled_metrics_card()
        log_card = self._build_log_card()
        # Give the two panels room for their natural content; on a short
        # desktop the page scrolls rather than squeezing controls until their
        # text is clipped.
        metrics_card.setMinimumHeight(310)
        log_card.setMinimumHeight(310)
        split.addWidget(metrics_card, 44)
        split.addWidget(log_card, 56)
        layout.addLayout(split, 1)

        layout.addWidget(self._build_upload_bar())

        scroller = QScrollArea()
        scroller.setObjectName("page")
        scroller.setWidgetResizable(True)
        scroller.setFrameShape(QFrame.NoFrame)
        scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroller.setWidget(content)
        return scroller

    def _build_connection_card(self) -> Card:
        card = Card()
        row = QHBoxLayout()
        row.setSpacing(0)

        def block(icon_name, title, value_text, color):
            wrap = QHBoxLayout()
            wrap.setSpacing(11)
            badge = QLabel()
            badge.setPixmap(icons.pixmap(icon_name, 21, color))
            badge.setFixedSize(38, 38)
            badge.setAlignment(Qt.AlignCenter)
            badge.setStyleSheet(f"background-color: {_rgba(color, 0.12)}; border-radius: 10px;")
            wrap.addWidget(badge)
            col = QVBoxLayout()
            col.setSpacing(1)
            caption = QLabel(title)
            caption.setObjectName("fieldLabel")
            value = QLabel(value_text)
            value.setObjectName("statusValue")
            col.addWidget(caption)
            col.addWidget(value)
            wrap.addLayout(col)
            return wrap, value

        server_block, self.lbl_server = block("server", "Server", self.cfg["server_url"], MUTED)
        self.lbl_server.setObjectName("link")
        row.addLayout(server_block)
        row.addStretch()
        row.addWidget(self._vline())
        row.addStretch()

        conn_block, self.lbl_connection = block("network", "Connection", "Disconnected", MUTED)
        self.lbl_connection.setStyleSheet(f"color: {MUTED}; font-weight: 700;")
        row.addLayout(conn_block)
        row.addStretch()
        row.addWidget(self._vline())
        row.addStretch()

        chan_block, self.lbl_channel = block("link", "Command Channel", "Stopped", MUTED)
        self.lbl_channel.setStyleSheet(f"color: {MUTED}; font-weight: 700;")
        row.addLayout(chan_block)
        row.addStretch()

        self.btn_connect = QPushButton("  Connect")
        self.btn_connect.setObjectName("primary")
        self.btn_connect.setCursor(Qt.PointingHandCursor)
        self.btn_connect.setIcon(icons.icon("power", 15, "#ffffff"))
        self.btn_connect.clicked.connect(self._on_toggle_connection)
        row.addWidget(self.btn_connect)

        card.body().addLayout(row)
        return card

    def _vline(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setStyleSheet(f"color: {BORDER};")
        line.setFixedHeight(38)
        return line

    def _build_overview_card(self) -> Card:
        card = Card("System Overview")
        grid = QHBoxLayout()
        grid.setSpacing(11)

        self.overview_tiles: dict[str, OverviewTile] = {}
        for key, label in metric_catalog.METRIC_LABELS.items():
            icon_name, color = METRIC_STYLE[key]
            tile = OverviewTile(OVERVIEW_TITLES[key], icon_name, color)
            self.overview_tiles[key] = tile
            grid.addWidget(tile, 1)

        card.body().addLayout(grid)
        return card

    # Only a handful of rows: this is a status panel, not a task manager.
    TOP_APPS_ROWS = 5

    def _build_top_apps_card(self) -> Card:
        card = Card("Top Applications")
        body = card.body()

        header = QHBoxLayout()
        for text, width, align in (
            ("Application", 0, Qt.AlignLeft),
            ("CPU", 90, Qt.AlignRight),
            ("Memory", 110, Qt.AlignRight),
        ):
            label = QLabel(text)
            label.setObjectName("fieldLabel")
            if width:
                label.setFixedWidth(width)
            header.addWidget(label, 1 if not width else 0, align)
        body.addLayout(header)

        self.top_app_rows = []
        for _ in range(self.TOP_APPS_ROWS):
            row = QHBoxLayout()
            name = QLabel("—")
            cpu = QLabel("")
            cpu.setFixedWidth(90)
            mem = QLabel("")
            mem.setFixedWidth(110)
            cpu.setStyleSheet(f"color: {BLUE}; font-weight: 600;")
            mem.setStyleSheet(f"color: {MUTED};")
            row.addWidget(name, 1, Qt.AlignLeft)
            row.addWidget(cpu, 0, Qt.AlignRight)
            row.addWidget(mem, 0, Qt.AlignRight)
            body.addLayout(row)
            self.top_app_rows.append((name, cpu, mem))

        self.lbl_top_apps_note = QLabel("Waiting for the first sample…")
        self.lbl_top_apps_note.setObjectName("hint")
        body.addWidget(self.lbl_top_apps_note)
        return card

    def _render_top_processes(self, processes: list) -> None:
        for index, (name, cpu, mem) in enumerate(self.top_app_rows):
            if index < len(processes):
                proc = processes[index]
                name.setText(str(proc.get("name", "?")))
                cpu.setText(f"{proc.get('cpu_percent', 0):.1f}% CPU")
                mem.setText(f"{proc.get('memory_rss_mb', 0):.0f} MB")
            else:
                name.setText("—")
                cpu.setText("")
                mem.setText("")

        if processes:
            self.lbl_top_apps_note.setText(
                f"Top {min(len(processes), self.TOP_APPS_ROWS)} of "
                f"{len(processes)} reported, by CPU share"
            )
        elif self.cfg["enabled_metrics"].get("top_processes", True):
            self.lbl_top_apps_note.setText("Waiting for the first sample…")
        else:
            self.lbl_top_apps_note.setText("Top Processes metric is disabled")

    def _build_enabled_metrics_card(self) -> Card:
        card = Card("Enabled Metrics")
        body = card.body()

        self.metric_toggles: dict[str, ToggleSwitch] = {}
        for key, (label, icon_name, color) in METRICS.items():
            row = QHBoxLayout()
            row.setSpacing(11)
            badge = QLabel()
            badge.setPixmap(icons.pixmap(icon_name, 16, color))
            badge.setFixedSize(26, 26)
            badge.setAlignment(Qt.AlignCenter)
            row.addWidget(badge)

            name = QLabel(
                f"{label} (Windows)" if key in metric_catalog.WINDOWS_ONLY else label
            )
            row.addWidget(name)
            row.addStretch()

            toggle = ToggleSwitch()
            toggle.setChecked(self.cfg["enabled_metrics"].get(key, True))
            toggle.toggled.connect(lambda on, k=key: self._on_metric_toggled(k, on))
            self.metric_toggles[key] = toggle
            row.addWidget(toggle)
            body.addLayout(row)

        body.addStretch()

        divider = QFrame()
        divider.setFrameShape(QFrame.HLine)
        divider.setStyleSheet(f"color: {DIVIDER};")
        body.addWidget(divider)

        interval_row = QHBoxLayout()
        interval_row.setSpacing(11)
        clock = QLabel()
        clock.setPixmap(icons.pixmap("clock", 16, MUTED))
        clock.setFixedSize(26, 26)
        clock.setAlignment(Qt.AlignCenter)
        interval_row.addWidget(clock)
        interval_row.addWidget(QLabel("Collection Interval"))
        interval_row.addStretch()

        self.combo_interval = QComboBox()
        self.combo_interval.setCursor(Qt.PointingHandCursor)
        self.combo_interval.setFixedWidth(140)
        current = int(self.cfg["collection_interval"])
        for seconds in sorted({*INTERVAL_PRESETS, current}):
            self.combo_interval.addItem(f"{seconds} seconds", seconds)
        self.combo_interval.setCurrentIndex(self.combo_interval.findData(current))
        self.combo_interval.currentIndexChanged.connect(self._on_interval_changed)
        interval_row.addWidget(self.combo_interval)
        body.addLayout(interval_row)
        return card

    def _build_log_card(self) -> Card:
        card = Card("Activity Log")
        clear = QPushButton("Clear")
        clear.setObjectName("ghost")
        clear.setCursor(Qt.PointingHandCursor)
        clear.clicked.connect(lambda: self.log_view.clear())
        card.header.addWidget(clear)

        self.log_view = ActivityLog()
        card.body().addWidget(self.log_view, 1)
        return card

    def _build_upload_bar(self) -> Card:
        card = Card()
        card.body().setContentsMargins(18, 12, 18, 12)
        row = QHBoxLayout()
        row.setSpacing(12)

        cloud = QLabel()
        cloud.setPixmap(icons.pixmap("cloud", 19, BLUE))
        cloud.setFixedSize(34, 34)
        cloud.setAlignment(Qt.AlignCenter)
        cloud.setStyleSheet(f"background-color: {_rgba(BLUE, 0.10)}; border-radius: 9px;")
        row.addWidget(cloud)

        self.lbl_last_upload = QLabel("Last Upload: never")
        row.addWidget(self.lbl_last_upload)
        row.addStretch()

        row.addWidget(QLabel("Upload Status"))
        self.lbl_upload_pct = QLabel("100%")
        self.lbl_upload_pct.setObjectName("badge")
        row.addWidget(self.lbl_upload_pct)
        row.addSpacing(24)

        self.lbl_queue = QLabel("Queue Size:  0")
        row.addWidget(self.lbl_queue)
        row.addSpacing(24)
        self.lbl_failed = QLabel("Failed Uploads:  0")
        row.addWidget(self.lbl_failed)

        row.addSpacing(8)
        row.addWidget(QSizeGrip(card), 0, Qt.AlignBottom | Qt.AlignRight)
        card.body().addLayout(row)
        return card

    # -- other pages --

    def _page_shell(self, title: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)
        return page, layout

    def _build_metrics_page(self) -> QWidget:
        page, layout = self._page_shell("Metrics")
        card = Card("Latest Readings")
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(10)

        self.detail_values: dict[str, QLabel] = {}
        for row, (key, label) in enumerate(metric_catalog.METRIC_LABELS.items()):
            name = QLabel(label)
            name.setObjectName("fieldLabel")
            value = QLabel("--")
            value.setObjectName("value")
            self.detail_values[key] = value
            grid.addWidget(name, row, 0)
            grid.addWidget(value, row, 1)
        grid.setColumnStretch(1, 1)
        card.body().addLayout(grid)
        layout.addWidget(card)

        note = Card("Platform")
        note_body = note.body()
        note_body.addWidget(
            self._wrapped(
                f"This host is {device_identity.get_platform_display()}. "
                f"{len(metric_catalog.SUPPORTED_METRIC_KEYS)} of "
                f"{len(metric_catalog.ALL_METRIC_KEYS)} metrics are available here."
            )
        )
        if not metric_catalog.IS_WINDOWS:
            note_body.addWidget(
                self._wrapped(
                    "Remote Desktop Connections is Windows-only. On this system it is not "
                    "collected and never appears in the telemetry payload."
                )
            )
        layout.addWidget(note)
        layout.addStretch()
        return page

    def _build_commands_page(self) -> QWidget:
        page, layout = self._page_shell("Commands")

        endpoint = Card("Command Endpoint")
        body = endpoint.body()
        row = QHBoxLayout()
        row.setSpacing(8)
        self.lbl_listening_url = QLabel("--")
        self.lbl_listening_url.setObjectName("link")
        self.lbl_listening_url.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(self.lbl_listening_url)
        row.addStretch()
        self.btn_copy_url = IconButton("copy", 15, MUTED, "Copy endpoint URL", style="iconBox")
        self.btn_copy_url.clicked.connect(self._on_copy_url)
        row.addWidget(self.btn_copy_url)
        body.addLayout(row)

        last_row = QHBoxLayout()
        last_label = QLabel("Last command received")
        last_label.setObjectName("fieldLabel")
        last_row.addWidget(last_label)
        last_row.addStretch()
        self.lbl_last_command = QLabel("None")
        self.lbl_last_command.setObjectName("value")
        last_row.addWidget(self.lbl_last_command)
        body.addLayout(last_row)
        layout.addWidget(endpoint)

        allowed = Card("Accepted Commands")
        allowed_body = allowed.body()
        allowed_body.addWidget(
            self._wrapped(
                "Every command passes the guardrails module before it can touch the OS. "
                "Anything not listed here is rejected and logged."
            )
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(7)
        for row_index, command in enumerate(sorted(guardrails.ALLOWED_COMMANDS)):
            name = QLabel(guardrails.command_label(command))
            name.setObjectName("value")
            detail = QLabel(self._command_detail(command))
            detail.setObjectName("hint")
            detail.setWordWrap(True)
            grid.addWidget(name, row_index, 0, Qt.AlignTop)
            grid.addWidget(detail, row_index, 1)
        grid.setColumnStretch(1, 1)
        allowed_body.addLayout(grid)
        layout.addWidget(allowed)
        layout.addStretch()
        return page

    def _command_detail(self, command: str) -> str:
        if command == "execute_shell":
            targets = ", ".join(sorted(guardrails.ALLOWED_SHELL_COMMANDS))
            return f"Allowlisted targets only: {targets}"
        if command == "start_process":
            return "Allowlisted executables only: " + ", ".join(
                sorted(guardrails.ALLOWED_PROCESS_EXECUTABLES)
            )
        if command == "stop_process":
            return "Refuses OS-critical processes"
        if command == "ota_update":
            hosts = sorted(guardrails.ALLOWED_OTA_HOSTS)
            return (
                "HTTPS + SHA-256 required; allowed hosts: " + ", ".join(hosts)
                if hosts
                else "No update hosts allowlisted — all OTA requests are rejected"
            )
        return "Requires the command to be addressed to this device ID"

    def _build_activity_page(self) -> QWidget:
        page, layout = self._page_shell("Activity Log")
        card = Card("Events")
        clear = QPushButton("Clear")
        clear.setObjectName("ghost")
        clear.setCursor(Qt.PointingHandCursor)
        clear.clicked.connect(lambda: self.full_log.clear())
        card.header.addWidget(clear)
        self.full_log = ActivityLog()
        card.body().addWidget(self.full_log, 1)
        layout.addWidget(card, 1)
        return page

    def _build_settings_page(self) -> QWidget:
        page, layout = self._page_shell("Settings")

        server = Card("Server")
        body = server.body()
        url_label = QLabel("Server URL")
        url_label.setObjectName("fieldLabel")
        body.addWidget(url_label)
        self.edit_server_url = QLineEdit(self.cfg["server_url"])
        self.edit_server_url.setPlaceholderText("http://localhost:8000")
        body.addWidget(self.edit_server_url)

        token_label = QLabel("Device Token")
        token_label.setObjectName("fieldLabel")
        body.addWidget(token_label)
        self.edit_token = QLineEdit(config.get_device_token())
        self.edit_token.setEchoMode(QLineEdit.Password)
        body.addWidget(self.edit_token)

        save_row = QHBoxLayout()
        btn_save_server = QPushButton("Save")
        btn_save_server.setObjectName("primary")
        btn_save_server.setCursor(Qt.PointingHandCursor)
        btn_save_server.clicked.connect(self._on_save_server)
        save_row.addWidget(btn_save_server)
        save_row.addStretch()
        body.addLayout(save_row)
        body.addWidget(
            self._wrapped(
                "Token stored encrypted with Windows DPAPI."
                if secure_store.is_encrypted()
                else "Token stored with owner-only (0600) file permissions.",
                "hint",
            )
        )
        layout.addWidget(server)

        hook = Card("Webhook Listener")
        hook_body = hook.body()
        hook_label = QLabel("Webhook URL")
        hook_label.setObjectName("fieldLabel")
        hook_body.addWidget(hook_label)

        hook_row = QHBoxLayout()
        hook_row.setSpacing(8)
        self.edit_webhook_url = QLineEdit(self.cfg["webhook_url"])
        self.edit_webhook_url.setPlaceholderText("http://localhost:5000")
        self.edit_webhook_url.returnPressed.connect(self._on_save_webhook)
        hook_row.addWidget(self.edit_webhook_url, 1)
        btn_save_hook = IconButton("save", 16, MUTED, "Save webhook URL", style="iconBox")
        btn_save_hook.clicked.connect(self._on_save_webhook)
        self.btn_save_hook = btn_save_hook
        hook_row.addWidget(btn_save_hook)
        hook_body.addLayout(hook_row)
        hook_body.addWidget(self._wrapped("Example: http://localhost:5000", "hint"))
        layout.addWidget(hook)
        layout.addStretch()
        return page

    def _build_about_page(self) -> QWidget:
        page, layout = self._page_shell("About")
        card = Card("wIoT OS Agent")
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(9)

        rows = (
            ("Agent Version", APP_VERSION),
            ("Device ID", self.device_id),
            ("Hostname", device_identity.get_hostname()),
            ("Platform", device_identity.get_platform_display()),
            ("Device ID file", str(device_identity.DEVICE_ID_PATH)),
            ("Config file", str(config.CONFIG_PATH)),
            ("Token storage", "Windows DPAPI" if secure_store.is_encrypted() else "0600 file"),
        )
        for row_index, (name, value) in enumerate(rows):
            key = QLabel(name)
            key.setObjectName("fieldLabel")
            val = QLabel(value)
            val.setObjectName("value")
            val.setWordWrap(True)
            val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(key, row_index, 0, Qt.AlignTop)
            grid.addWidget(val, row_index, 1)
        grid.setColumnStretch(1, 1)
        card.body().addLayout(grid)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _wrapped(self, text: str, object_name: str = "") -> QLabel:
        label = QLabel(text)
        if object_name:
            label.setObjectName(object_name)
        label.setWordWrap(True)
        return label

    # ---------------------------------------------------------- handlers --

    def _on_toggle_connection(self) -> None:
        if self.runtime.is_running:
            self.runtime.stop()
            self._set_connected(False)
        else:
            self.runtime.start()
            self._set_connected(True)

    def _set_connected(self, running: bool, announce: bool = True) -> None:
        if running:
            self.btn_connect.setText("  Disconnect")
            self.btn_connect.setObjectName("danger")
            self.btn_connect.setIcon(icons.icon("power", 15, RED))
            self.side_dot.set_color(GREEN_DOT)
            self.side_status.setText("Online")
            self.side_status.setStyleSheet(f"color: {GREEN}; font-weight: 600;")
        else:
            self.btn_connect.setText("  Connect")
            self.btn_connect.setObjectName("primary")
            self.btn_connect.setIcon(icons.icon("power", 15, "#ffffff"))
            self.side_dot.set_color(DIM)
            self.side_status.setText("Offline")
            self.side_status.setStyleSheet(f"color: {MUTED}; font-weight: 600;")
            self._set_connection_label(False)
        self.btn_connect.style().unpolish(self.btn_connect)
        self.btn_connect.style().polish(self.btn_connect)
        self._update_tray_state(running)
        if announce:
            # Focus would otherwise stay on a button whose meaning just flipped.
            self.setFocus(Qt.OtherFocusReason)

    def _set_connection_label(self, connected: bool) -> None:
        self.lbl_connection.setText("Connected" if connected else "Disconnected")
        self.lbl_connection.setStyleSheet(
            f"color: {GREEN if connected else MUTED}; font-weight: 700;"
        )

    def _on_metric_toggled(self, key: str, checked: bool) -> None:
        self.cfg["enabled_metrics"][key] = checked
        self.runtime.apply_config(self.cfg)
        if key == "top_processes" and not checked:
            self._render_top_processes([])
        if not checked:
            self.overview_tiles[key].set_value("--", "", "Disabled")
            self.detail_values[key].setText("Disabled")
        self.logger.log("INFO", f"{METRICS[key][0]} {'enabled' if checked else 'disabled'}")

    def _on_interval_changed(self, _index: int) -> None:
        value = int(self.combo_interval.currentData())
        self.cfg["collection_interval"] = value
        self.runtime.apply_config(self.cfg)
        self.logger.log("INFO", f"Collection interval set to {value} seconds")

    def _on_save_server(self) -> None:
        try:
            url = telemetry_client.validate_server_url(self.edit_server_url.text())
        except ValueError as e:
            self.logger.log("ERROR", "Server URL not saved", str(e))
            self.edit_server_url.setText(self.cfg["server_url"])
            return

        self.edit_server_url.setText(url)
        token = self.edit_token.text().strip()

        problem = config.validate_device_token(token)
        if problem:
            # Reported without ever echoing the token value.
            self.logger.log("WARNING", "Configuration error", problem)

        self.cfg["server_url"] = url
        try:
            config.set_device_token(token)
        except OSError as e:
            self.logger.log("ERROR", "Could not store device token", str(e))
            return
        self.runtime.apply_config(self.cfg)
        self.lbl_server.setText(url)
        self.side_server.setText(url)
        self.logger.log("INFO", "Server settings saved", url)

    def _on_save_webhook(self) -> None:
        url = self.edit_webhook_url.text().strip()
        if not url:
            self.logger.log("WARNING", "Webhook URL not saved", "URL cannot be empty")
            self.edit_webhook_url.setText(self.cfg["webhook_url"])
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
            # Rebind only while the agent is running; the listener's lifetime
            # belongs to the agent, not to this window.
            self._start_webhook(url)
        self.btn_save_hook.flash(GREEN, MUTED)
        self.logger.log("INFO", "Webhook URL saved", url)

    def _start_webhook(self, url: str) -> None:
        self.runtime.start_webhook(url)
        # The bind can fail asynchronously on the webhook thread, so reflect
        # the real outcome shortly after rather than assuming success.
        QTimer.singleShot(1300, self._refresh_webhook_status)

    def _refresh_webhook_status(self) -> None:
        running = self.webhook.is_running and not self.webhook.last_error
        self.lbl_channel.setText("Connected" if running else "Stopped")
        self.lbl_channel.setStyleSheet(f"color: {GREEN if running else RED}; font-weight: 700;")
        self.lbl_listening_url.setText(
            f"http://{self.webhook.host}:{self.webhook.port}/command" if running else "--"
        )

    def _on_copy_device_id(self) -> None:
        QGuiApplication.clipboard().setText(self.device_id)
        self.btn_copy_id.flash(GREEN, MUTED)

    def _on_copy_url(self) -> None:
        QGuiApplication.clipboard().setText(self.lbl_listening_url.text())
        self.btn_copy_url.flash(GREEN, MUTED)

    # -- periodic refresh --

    def _refresh_runtime_stats(self) -> None:
        stats = self.runtime.stats()

        # Uptime of the agent, not of this window: the agent may have been
        # collecting for hours before the GUI was reopened from the tray.
        elapsed = stats["uptime"]
        hours, remainder = divmod(elapsed, 3600)
        minutes, seconds = divmod(remainder, 60)
        self.side_uptime.setText(
            f"{hours}h {minutes}m {seconds}s" if hours else f"{minutes}m {seconds}s"
        )

        self.lbl_queue.setText(f"Queue Size:  {stats['queue_size']}")
        self.lbl_failed.setText(f"Failed Uploads:  {stats['uploads_failed']}")
        self.lbl_upload_pct.setText(f"{stats['success_rate']}%")

        if self._last_upload is not None:
            ago = int((datetime.now() - self._last_upload).total_seconds())
            when = f"{ago} seconds ago" if ago < 60 else f"{ago // 60} minutes ago"
            self.lbl_last_upload.setText(f"Last Upload: {when}")

    # -- callbacks invoked from background threads: emit signals only --

    def _on_runtime_event(self, event: str, payload: dict) -> None:
        """Single entry point for everything the runtime reports. Runs on a
        background thread, so it only emits queued Qt signals."""
        if event == "sample":
            self.bridge.sample.emit(payload)
        elif event == "upload":
            self.bridge.upload_result.emit(payload["when"], payload["ok"], payload["message"])
        elif event == "registered":
            self.bridge.registered.emit(payload["ok"], payload["message"])
        elif event == "command" and payload.get("type") == "command_received":
            self.bridge.command_received.emit(
                payload["command"], datetime.now().strftime("%H:%M:%S")
            )

    def _on_log_event(self, timestamp: datetime, level: str, event: str, message: str) -> None:
        self.bridge.log_line.emit(timestamp, level, event, message)

    # -- state synchronisation --

    def _refresh_from_runtime(self) -> None:
        """Render the runtime's current state. Called when the window is
        built and every time it is reopened from the tray, so a reattached
        GUI never shows stale state."""
        running = self.runtime.is_running
        self._set_connected(running, announce=False)
        self._refresh_webhook_status()

        if self.runtime.last_sample:
            self._on_sample(self.runtime.last_sample)

        if self.runtime.last_upload_at:
            self._last_upload = self.runtime.last_upload_at
            self.lbl_last_upload.setText(
                "Last Upload: " + self.runtime.last_upload_at.strftime("%I:%M:%S %p").lstrip("0")
            )
        if self.runtime.last_upload_ok is not None:
            self._set_connection_label(self.runtime.last_upload_ok)

        if self.runtime.last_command:
            self.lbl_last_command.setText(
                f"{self.runtime.last_command} at {self.runtime.last_command_at}"
            )

        self._refresh_runtime_stats()

    # -- slots on the GUI thread --

    def _on_sample(self, payload: dict) -> None:
        """Render one collected sample into the overview tiles."""
        def show(key, value, unit="", sub=""):
            if key in self.overview_tiles:
                self.overview_tiles[key].set_value(value, unit, sub)
            if key in self.detail_values:
                self.detail_values[key].setText(f"{value} {unit}".strip() + (f"  ({sub})" if sub else ""))

        if "cpu_percent" in payload:
            show("cpu_utilization", f"{payload['cpu_percent']:.0f}", "%")

        memory = payload.get("memory")
        if isinstance(memory, dict):
            used, total = memory.get("used"), memory.get("total")
            sub = f"{_human_bytes(used)} / {_human_bytes(total)}" if used and total else ""
            show("memory_utilization", f"{memory.get('percent', 0):.0f}", "%", sub)

        if "total_threads" in payload:
            show("running_threads", str(payload["total_threads"]), "", "Total")

        if "running_applications_count" in payload:
            show("running_applications", str(payload["running_applications_count"]), "", "Running")

        if "network_latency_ms" in payload:
            latency = payload["network_latency_ms"]
            if latency is None:
                show("network_response_time", "--", "", "Unavailable")
            else:
                show("network_response_time", f"{latency:.0f}", "ms", config.PING_TARGET_HOST)

        if "rdp_sessions" in payload:
            sessions = payload["rdp_sessions"]
            count = len(sessions) if isinstance(sessions, list) else 0
            sub = "Active Sessions" if isinstance(sessions, list) else str(sessions)
            show("remote_desktop_connections", str(count), "", sub)

        if "top_processes" in payload:
            processes = payload["top_processes"] or []
            self._render_top_processes(processes)
            busiest = processes[0]["name"] if processes else "—"
            show("top_processes", str(len(processes)), "", f"Busiest: {busiest}")

    def _on_upload_result(self, when: datetime, ok: bool, message: str) -> None:
        if ok:
            self._last_upload = when
            self.lbl_last_upload.setText("Last Upload: just now")
            self._set_connection_label(True)
        else:
            self._set_connection_label(False)

    def _on_registered(self, ok: bool, message: str) -> None:
        self._set_connection_label(ok)

    def _on_command_received(self, command: str, when: str) -> None:
        self.lbl_last_command.setText(f"{command} at {when}")

    def _append_log(self, timestamp: datetime, level: str, event: str, message: str) -> None:
        self.log_view.append(timestamp, level, event, message)
        self.full_log.append(timestamp, level, event, message)

    # ------------------------------------------------- tray / lifetime --

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(icons.icon("network", 32, BLUE))
        self.tray.setToolTip("wIoT OS Agent")

        menu = QMenu()
        self.act_open = menu.addAction("Open wIoT Agent")
        self.act_open.triggered.connect(self.show_from_tray)
        menu.addSeparator()
        self.act_start = menu.addAction("Start Agent")
        self.act_start.triggered.connect(self._tray_start)
        self.act_stop = menu.addAction("Stop Agent")
        self.act_stop.triggered.connect(self._tray_stop)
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
        """Reattach the window to the running agent and show current state."""
        self._refresh_from_runtime()
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _tray_start(self) -> None:
        if self.runtime.start():
            self._set_connected(True)

    def _tray_stop(self) -> None:
        if self.runtime.stop():
            self._set_connected(False)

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

    def _update_tray_state(self, running: bool) -> None:
        self.act_start.setEnabled(not running)
        self.act_stop.setEnabled(running)
        self.tray.setToolTip(
            f"wIoT OS Agent — {'running' if running else 'stopped'}"
        )

    def closeEvent(self, event) -> None:
        """Closing the window hides it; it never stops the agent.

        Only "Exit" (tray menu) or "Stop Agent" end background work. Without
        a system tray there is no way to get the window back, so there the
        close must genuinely quit.
        """
        if self._exiting or not self.tray_available:
            self._ticker.stop()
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
