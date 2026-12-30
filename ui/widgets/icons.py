"""The interface's own icons: one rounded line, the same weight at every size."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ui.theme import color as color_token


PATHS = {
    "text": '<path d="M5 7.5V5.5h14v2M12 5.5v13M9.5 18.5h5"/>',
    "script": '<path d="M7.5 3H14l5 5v10.5a2.5 2.5 0 0 1-2.5 2.5h-9A2.5 2.5 0 0 1 5 18.5v-13A2.5 2.5 0 0 1 7.5 3Z"/><path d="M14 3v3.5A1.5 1.5 0 0 0 15.5 8H19M9 13h6M9 16.5h4"/>',
    "sparkles": '<path d="M10.5 3.5c.6 3.9 2.6 5.9 6.5 6.5-3.9.6-5.9 2.6-6.5 6.5-.6-3.9-2.6-5.9-6.5-6.5 3.9-.6 5.9-2.6 6.5-6.5Z"/><path d="M18 14.5c.3 1.7 1.3 2.7 3 3-1.7.3-2.7 1.3-3 3-.3-1.7-1.3-2.7-3-3 1.7-.3 2.7-1.3 3-3Z"/>',
    "settings": '<path d="M9.4 5.5L9.7 2.99L14.3 2.99L14.6 5.5L16.33 6.5L18.65 5.5L20.95 9.49L18.93 11L18.93 13L20.95 14.51L18.65 18.5L16.33 17.5L14.6 18.5L14.3 21.01L9.7 21.01L9.4 18.5L7.67 17.5L5.35 18.5L3.05 14.51L5.07 13L5.07 11L3.05 9.49L5.35 5.5L7.67 6.5Z"/><circle cx="12" cy="12" r="2.9"/>',
    "moon": '<path d="M20.5 15.5A8.5 8.5 0 1 1 8.5 3.5 6.8 6.8 0 0 0 20.5 15.5Z"/>',
    "scan": '<path d="M4 8V6.5A2.5 2.5 0 0 1 6.5 4H8M16 4h1.5A2.5 2.5 0 0 1 20 6.5V8M20 16v1.5a2.5 2.5 0 0 1-2.5 2.5H16M8 20H6.5A2.5 2.5 0 0 1 4 17.5V16"/><path d="M8.5 10h7M8.5 14h4.5"/>',
    "languages": '<path d="M3.5 6.5h9.5M8 4.5v2M11 6.5c-.7 3.3-3 6-6.5 7.5M6 10c1.2 1.8 2.9 3.2 5 4M12.5 20l4-9 4 9M14 17h5"/>',
    "eraser": '<path d="M9 19.5 4.6 15.1a1.8 1.8 0 0 1 0-2.5l8.5-8.5a1.8 1.8 0 0 1 2.5 0l4.3 4.3a1.8 1.8 0 0 1 0 2.5L11.3 19.5Z"/><path d="m8.5 8.8 6.7 6.7M11.3 19.5H20"/>',
    "brush": '<path d="M9.5 13.5 18.6 3.8a1.6 1.6 0 0 1 2.3 2.2l-9.4 9.4"/><path d="M8.5 13.5a3.5 3.5 0 0 0-3.5 3.6c0 1.6-1 2.4-2 2.9 1.2.7 2.6 1 4 1a4.4 4.4 0 0 0 4.5-4.4Z"/>',
    "pipette": '<path d="m19 3 2 2-3.5 3.5 1 1-2 2-1-1L8 18H4v-4l7.5-7.5-1-1 2-2 1 1Z"/><path d="m6 14 4 4"/>',
    "workflow": '<rect x="3.5" y="3.5" width="7" height="7" rx="2"/><rect x="13.5" y="13.5" width="7" height="7" rx="2"/><path d="M10.5 7H14a3 3 0 0 1 3 3v3.5"/>',
    "burst": '<path d="M12 2.6L14.3 6.46L18.65 5.35L17.54 9.7L21.4 12L17.54 14.3L18.65 18.65L14.3 17.54L12 21.4L9.7 17.54L5.35 18.65L6.46 14.3L2.6 12L6.46 9.7L5.35 5.35L9.7 6.46Z"/>',
    "bandage": '<path d="m4.2 13.2 9-9a3.2 3.2 0 0 1 4.6 0l2 2a3.2 3.2 0 0 1 0 4.6l-9 9a3.2 3.2 0 0 1-4.6 0l-2-2a3.2 3.2 0 0 1 0-4.6Z"/><path d="m8.7 8.7 6.6 6.6M12 10.8v.01M12 13.2v.01"/>',
    "panel": '<rect x="3" y="4.5" width="18" height="15" rx="3"/><path d="M15 4.5v15"/>',
    "layers": '<path d="M12.9 3.7 20 7.3a.8.8 0 0 1 0 1.4l-7.1 3.6a2 2 0 0 1-1.8 0L4 8.7a.8.8 0 0 1 0-1.4l7.1-3.6a2 2 0 0 1 1.8 0Z"/><path d="m3.8 12.3 7.3 3.7a2 2 0 0 0 1.8 0l7.3-3.7M3.8 16.3l7.3 3.7a2 2 0 0 0 1.8 0l7.3-3.7"/>',
    "images": '<rect x="3" y="4.5" width="18" height="15" rx="3"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m20.5 14.5-3.6-3.6a1.5 1.5 0 0 0-2.1 0L6.5 19.2"/>',
    "folder": '<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5h3.2a2 2 0 0 1 1.5.7l.9 1.1a2 2 0 0 0 1.5.7h5.9A2.5 2.5 0 0 1 21 10v6.5a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 16.5Z"/>',
    "eye": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="m3 3 18 18"/><path d="M10.6 6.2A11 11 0 0 1 12 6c6.5 0 10 6 10 6a18 18 0 0 1-3 3.8M6.5 6.5C3.6 8.4 2 12 2 12s3.5 6 10 6c1.2 0 2.3-.2 3.3-.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10.5" rx="3"/><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3"/>',
    "unlock": '<rect x="5" y="10.5" width="14" height="10.5" rx="3"/><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 6.7-1.5"/>',
    "copy": '<rect x="8.5" y="8.5" width="12" height="12" rx="2.5"/><path d="M15.5 8.5V6A2.5 2.5 0 0 0 13 3.5H6A2.5 2.5 0 0 0 3.5 6v7A2.5 2.5 0 0 0 6 15.5h2.5"/>',
    "edit": '<path d="M15.8 4.2a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/><path d="m13.5 6.5 3 3"/>',
    "arrow-up": '<path d="m6 10 6-6 6 6M12 4v16"/>',
    "arrow-down": '<path d="m6 14 6 6 6-6M12 20V4"/>',
    "arrow-left": '<path d="m10 6-6 6 6 6M4 12h16"/>',
    "arrow-right": '<path d="m14 6 6 6-6 6M20 12H4"/>',
    "expand": '<path d="M15 3h6v6M21 3l-7 7M9 21H3v-6M3 21l7-7"/>',
    "maximize": '<path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M21 16v3a2 2 0 0 1-2 2h-3M3 16v3a2 2 0 0 0 2 2h3"/>',
    "chevron-left": '<path d="m15 18-6-6 6-6"/>',
    "chevron-right": '<path d="m9 18 6-6-6-6"/>',
    "send-out": '<path d="M13.5 4.5h6v6M19.5 4.5 11 13M17.5 14.5V17a2.5 2.5 0 0 1-2.5 2.5H7A2.5 2.5 0 0 1 4.5 17V9A2.5 2.5 0 0 1 7 6.5h2.5"/>',
    "strip": '<rect x="2.5" y="6.5" width="5" height="11" rx="1.5"/><rect x="9.5" y="6.5" width="5" height="11" rx="1.5"/><rect x="16.5" y="6.5" width="5" height="11" rx="1.5"/>',
    "grid": '<rect x="3.5" y="3.5" width="7" height="7" rx="2"/><rect x="13.5" y="3.5" width="7" height="7" rx="2"/><rect x="3.5" y="13.5" width="7" height="7" rx="2"/><rect x="13.5" y="13.5" width="7" height="7" rx="2"/>',
    "list": '<path d="M9 6h11.5M9 12h11.5M9 18h11.5"/><circle cx="4.5" cy="6" r="1.2" fill="INK" stroke="none"/><circle cx="4.5" cy="12" r="1.2" fill="INK" stroke="none"/><circle cx="4.5" cy="18" r="1.2" fill="INK" stroke="none"/>',
    "more": '<circle cx="12" cy="5.5" r="1.5" fill="INK" stroke="none"/><circle cx="12" cy="12" r="1.5" fill="INK" stroke="none"/><circle cx="12" cy="18.5" r="1.5" fill="INK" stroke="none"/>',
    "save": '<path d="M6.5 3.5h9.2a2 2 0 0 1 1.4.6l2.8 2.8a2 2 0 0 1 .6 1.4v9.2a3 3 0 0 1-3 3h-11a3 3 0 0 1-3-3v-11a3 3 0 0 1 3-3Z"/><path d="M8.5 3.5V7a1 1 0 0 0 1 1h4.5a1 1 0 0 0 1-1V3.5M7.5 20.5V15a1 1 0 0 1 1-1h7a1 1 0 0 1 1 1v5.5"/>',
    "download": '<path d="M12 3.5v11.5M7.5 10.5 12 15l4.5-4.5M4.5 15.5v2a3 3 0 0 0 3 3h9a3 3 0 0 0 3-3v-2"/>',
    "trash": '<path d="M4 6.5h16M9.5 6.5V5A1.5 1.5 0 0 1 11 3.5h2A1.5 1.5 0 0 1 14.5 5v1.5M6 6.5l.8 11.7a2.5 2.5 0 0 0 2.5 2.3h5.4a2.5 2.5 0 0 0 2.5-2.3L18 6.5M10 11v5M14 11v5"/>',
    "clipboard": '<rect x="5.5" y="4.5" width="13" height="16.5" rx="2.5"/><path d="M9 4.5V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v.5M9 11h6M9 15h4"/>',
    "logo": '<path d="m4 8 4-4 4 4-4 4Z"/><path d="m12 8 4-4 4 4-4 4Z"/><path d="m8 16 4-4 4 4-4 4Z"/>',
    "history": '<path d="M3.5 12a8.5 8.5 0 1 0 2.7-6.2L3.5 8.5"/><path d="M3.5 4v4.5H8M12 7.5V12l3 2"/>',
    "undo": '<path d="M8.5 5 4 9.5 8.5 14"/><path d="M4 9.5h10.5a5.25 5.25 0 0 1 0 10.5H11"/>',
    "redo": '<path d="M15.5 5 20 9.5 15.5 14"/><path d="M20 9.5H9.5a5.25 5.25 0 0 0 0 10.5H13"/>',
    "refresh": '<path d="M20.5 12a8.5 8.5 0 1 1-8.5-8.5c2.4 0 4.6.9 6.3 2.6l2.2 2.4"/><path d="M20.5 3.5v5h-5"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.3a2.5 2.5 0 1 1 3.7 2.2c-.8.5-1.3 1-1.3 2"/><circle cx="12" cy="16.8" r="1.2" fill="INK" stroke="none"/>',
    "plus": '<path d="M5 12h14M12 5v14"/>',
    "minus": '<path d="M5 12h14"/>',
    "square": '<rect x="5" y="5" width="14" height="14" rx="3"/>',
    "x": '<path d="m6 6 12 12M18 6 6 18"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7"/>',
    "stamp": '<path d="M8 13h8l2 4H6Z"/><path d="M9 13V9a3 3 0 0 1 6 0v4"/><path d="M5 21h14"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
    "alert": '<path d="M10.3 4.3 2.9 17.3a2 2 0 0 0 1.7 3h14.8a2 2 0 0 0 1.7-3L13.7 4.3a2 2 0 0 0-3.4 0Z"/><path d="M12 9.5v4"/><circle cx="12" cy="16.8" r="1.2" fill="INK" stroke="none"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><circle cx="12" cy="7.7" r="1.2" fill="INK" stroke="none"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
}


# The line's width in screen pixels, whatever the icon's size; the chosen tool is bolder.
STROKE, STROKE_BOLD = 1.5, 1.9

# Windows draws at any of these scales; one bitmap per scale keeps lines sharp.
SCALES = (1.0, 1.25, 1.5, 1.75, 2.0, 3.0)


@lru_cache(maxsize=256)
def icon(name: str, color: str = color_token("text2"), size: int = 16, bold: bool = False) -> QIcon:
    """Return an implicitly-shared icon without rasterizing the SVG again.

    Layer lists can request hundreds of identical eye/lock icons while a page
    is loaded. QIcon is implicitly shared, so reusing it is both safe and much
    cheaper than constructing a QSvgRenderer for every row.
    """
    path = PATHS.get(name, PATHS["info"])
    result = QIcon()
    # Qt lightens a disabled icon on a dark palette: it looked more available.
    for mode, tint in ((QIcon.Normal, color), (QIcon.Disabled, color_token("disabled"))):
        _add_glyph(result, path, tint, size, mode, STROKE_BOLD if bold else STROKE)
    return result


def _add_glyph(result: QIcon, path: str, color: str, size: int, mode: QIcon.Mode, stroke: float = 1.5) -> None:
    path = path.replace("INK", color)  # solid dots take the line's colour
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{stroke * 24 / max(size, 14):.2f}" stroke-linecap="round" stroke-linejoin="round">{path}</svg>'
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    for scale in SCALES:
        pixels = round(size * scale)
        pixmap = QPixmap(pixels, pixels)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        result.addPixmap(pixmap, mode)


def spaced(source: QIcon, height: int, gap: int = 4) -> QIcon:
    """The same icon with room at its right: Qt leaves only 4 px before the text."""
    result = QIcon()
    for mode in (QIcon.Normal, QIcon.Disabled):
        for scale in SCALES:
            pixmap = QPixmap(round((height + gap) * scale), round(height * scale))
            pixmap.setDevicePixelRatio(scale)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.drawPixmap(0, 0, source.pixmap(QSize(height, height), scale, mode))
            painter.end()
            result.addPixmap(pixmap, mode)
    return result


def swatch_icon(value: QColor | str, size: int = 16) -> QIcon:
    """A colour sample, outlined: a white one would vanish on a pale button."""
    result = QIcon()
    for scale in SCALES:
        pixmap = QPixmap(round(size * scale), round(size * scale))
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor(color_token("control")))
        painter.setBrush(QColor(value))
        painter.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), 3, 3)
        painter.end()
        result.addPixmap(pixmap)
    return result
