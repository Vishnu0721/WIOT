"""Inline SVG icon assets and rendering helpers.

Icons are stored as SVG source with a `{c}` placeholder for the stroke/fill
colour, so a single definition can be rendered in any accent colour. Keeping
them inline avoids shipping binary asset files with the app.
"""

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_STROKE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
)


def _stroke(body: str) -> str:
    return _STROKE.format(c="{c}", body=body)


ICONS = {
    "cpu": _stroke(
        '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/>'
        '<path d="M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2"/>'
    ),
    "memory": _stroke(
        '<rect x="2" y="7" width="20" height="10" rx="2"/><path d="M6 11v2M10 11v2M14 11v2M18 11v2"/>'
    ),
    "threads": _stroke('<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>'),
    "apps": _stroke(
        '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/>'
        '<rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>'
    ),
    "network": _stroke(
        '<path d="M5 12.55a11 11 0 0 1 14.08 0M1.42 9a16 16 0 0 1 21.16 0M8.53 16.11a6 6 0 0 1 6.95 0"/>'
        '<path d="M12 20h.01"/>'
    ),
    "monitor": _stroke('<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>'),
    "clock": _stroke('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
    "shield": _stroke('<path d="M12 2l8 4v6c0 5-3.4 8.8-8 10-4.6-1.2-8-5-8-10V6z"/><path d="M9 12l2 2 4-4"/>'),
    "copy": _stroke(
        '<rect x="9" y="9" width="12" height="12" rx="2"/>'
        '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'
    ),
    "trash": _stroke(
        '<path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>'
    ),
    "gear": _stroke(
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33'
        ' 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2'
        ' 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0'
        ' 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65'
        ' 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1'
        ' 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0'
        ' 0-1.51 1z"/>'
    ),
    # --- navigation ---
    "home": _stroke('<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9.5 21v-6h5v6"/>'),
    "chart": _stroke('<path d="M3 3v18h18"/><path d="M7 15l4-5 3 3 5-7"/>'),
    "terminal": _stroke('<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M7 9l3 3-3 3M13 15h4"/>'),
    "file": _stroke(
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 3v5h5M9 13h6M9 17h6"/>'
    ),
    "info": _stroke('<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 7.5h.01"/>'),
    # --- status strip ---
    "server": _stroke(
        '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/>'
        '<path d="M7 7.5h.01M7 16.5h.01"/>'
    ),
    "link": _stroke(
        '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.5 1.5"/>'
        '<path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.5-1.5"/>'
    ),
    "cloud": _stroke(
        '<path d="M18 17h.5a3.5 3.5 0 0 0 0-7h-.6A6 6 0 1 0 7 15.9"/><path d="M12 13v8M9 16l3-3 3 3"/>'
    ),
    "power": _stroke('<path d="M12 3v9"/><path d="M6.5 6.5a8 8 0 1 0 11 0"/>'),
    "chevron": _stroke('<path d="M6 9l6 6 6-6"/>'),
    "save": _stroke(
        '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>'
        '<path d="M17 21v-8H7v8M7 3v5h8"/>'
    ),
    "minimize": _stroke('<path d="M5 12h14"/>'),
    "maximize": _stroke('<rect x="5" y="5" width="14" height="14" rx="2"/>'),
    "close": _stroke('<path d="M6 6l12 12M18 6L6 18"/>'),
    # Filled glyphs — these ignore the stroke settings above.
    "play": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M7 4l13 8-13 8z" fill="{c}"/></svg>',
    "stop": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect x="6" y="6" width="12" height="12" rx="2" fill="{c}"/></svg>'
    ),
}


def pixmap(name: str, size: int, color: str) -> QPixmap:
    """Render an icon to a device-pixel-ratio-aware pixmap."""
    svg = ICONS[name].replace("{c}", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))

    screen = QGuiApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen else 1.0

    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    # Render into an explicit rect in *logical* coordinates. A painter on a
    # pixmap with a devicePixelRatio works in logical units, but the no-arg
    # render() targets the device-sized viewport — which would draw the icon
    # `dpr` times too large and clip it to the top-left corner.
    renderer.render(painter, QRectF(0, 0, pm.width() / dpr, pm.height() / dpr))
    painter.end()
    return pm


def icon(name: str, size: int, color: str) -> QIcon:
    return QIcon(pixmap(name, size, color))
