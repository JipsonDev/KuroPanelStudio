"""Colour tokens and the stylesheet built from them.

The stylesheet writes ``@name`` instead of a colour, and painted widgets read
the same names here, so a surface or an accent changes in one place.
"""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette

_ASSETS = Path(__file__).resolve().parent.parent / "assets"
# Outfit, shipped with the program under a name of its own (assets/fonts).
UI_FONT = "KuroPanel UI"

COLORS = {
    # The neutral greys of macOS in dark mode around a darker table: the page is
    # the brightest thing.
    "canvas": "#141416",
    "bg0": "#19191B",
    "bg1": "#1D1D1F",
    "bg2": "#242426",
    "bg3": "#2F2F32",
    "bg4": "#3A3A3D",
    "bg5": "#48484C",
    "selected": "#59312F",
    # Lines: dividers are the gaps between panels, a field has its own line, and
    # what is small and has to be found (a box to tick) uses the control line.
    "divider": "#101011",
    "rule": "#303033",
    "float_border": "#4B4B50",
    "line_field": "#3D3D41",
    "page_edge": "#4B4B50",
    "control": "#7E7E8A",
    # Text.
    "text": "#F5F5F7",
    "text2": "#BDBDC4",
    "text3": "#A6A6AE",
    "disabled": "#73737E",
    # Accent: filled for the main action, soft for what is chosen.
    "accent": "#FF5C4D",
    "accent_hover": "#FF7668",
    "accent_press": "#E24B3D",
    "accent_text": "#FF9084",
    # The focus ring: the accent at two thirds over a field, opaque so its corners join.
    "focus_ring": "#AD473E",
    "on_accent": "#1B0503",
    # States. The error is pinker than the accent and always carries text.
    "success": "#5BD19A",
    "success_bg": "#19372A",
    "success_line": "#3BA871",
    "warning": "#F5B955",
    "error": "#FF7F9C",
    "error_bg": "#46212C",
    "info": "#8DB9FF",
    # A switch that is on, as in iOS.
    "switch_on": "#32C75A",
}


def load_fonts() -> None:
    """Every computer shows the same letters, whatever fonts it has installed."""
    if UI_FONT not in QFontDatabase.families():
        for path in sorted((_ASSETS / "fonts").glob("*.ttf")):
            QFontDatabase.addApplicationFont(str(path))


def color(name: str) -> str:
    return COLORS[name]


def dark_palette() -> QPalette:
    """For what the stylesheet does not reach: system dialogs, links, hints."""
    palette = QPalette()
    for role, name in (
        (QPalette.Window, "bg2"), (QPalette.WindowText, "text"), (QPalette.Base, "bg0"),
        (QPalette.AlternateBase, "bg1"), (QPalette.Text, "text"), (QPalette.Button, "bg3"),
        (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "bg3"), (QPalette.ToolTipText, "text"),
        (QPalette.PlaceholderText, "text3"), (QPalette.Highlight, "accent"),
        (QPalette.HighlightedText, "on_accent"), (QPalette.Link, "accent_text"),
    ):
        palette.setColor(role, QColor(COLORS[name]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(COLORS["disabled"]))
    return palette


def apply_dark(app) -> None:
    """Dark title bars and dialogs too, whatever Windows is set to."""
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):  # Qt 6.8 and later
        hints.setColorScheme(Qt.ColorScheme.Dark)
    app.setPalette(dark_palette())


def stylesheet() -> str:
    source = (_ASSETS / "styles" / "theme.qss").read_text(encoding="utf-8")
    # The path goes in last: an «@» in the install folder is not a colour. It is
    # absolute so the icons load whatever folder the program starts from.
    source = source.replace("@ui_font", UI_FONT)
    source = re.sub(r"@(?!icons\b)([a-z][a-z0-9_]*)", lambda match: COLORS[match[1]], source)
    return source.replace("@icons", (_ASSETS / "icons").as_posix())
