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
    # Neutral charcoal around a darker table: the page is the brightest thing.
    "canvas": "#131315",
    "bg0": "#17171A",
    "bg1": "#1C1C1F",
    "bg2": "#222226",
    "bg3": "#303036",
    "bg4": "#3B3B42",
    "bg5": "#4A4A53",
    "selected": "#432825",
    # Lines: dividers are the gaps between panels, a field has its own line, and
    # what is small and has to be found (a box to tick) uses the control line.
    "divider": "#0E0E10",
    "rule": "#35353B",
    "float_border": "#45454E",
    "line_field": "#404048",
    "page_edge": "#45454E",
    "control": "#7E7E8A",
    # Text.
    "text": "#EDEDF0",
    "text2": "#B9B9C3",
    "text3": "#A8A8B3",
    "disabled": "#73737E",
    # Accent: filled for the main action, soft for what is chosen.
    "accent": "#FF5C4D",
    "accent_hover": "#FF7668",
    "accent_press": "#E24B3D",
    "accent_text": "#FF9084",
    "on_accent": "#1B0503",
    # States. The error is pinker than the accent and always carries text.
    "success": "#5BD19A",
    "success_bg": "#19372A",
    "success_line": "#3BA871",
    "warning": "#F5B955",
    "error": "#FF7F9C",
    "error_bg": "#46212C",
    "info": "#8DB9FF",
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
