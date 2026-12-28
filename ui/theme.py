"""Colour tokens and the stylesheet built from them.

The stylesheet writes ``@name`` instead of a colour, and painted widgets read
the same names here, so a surface or an accent changes in one place.
"""
from __future__ import annotations

import re
from pathlib import Path

_ASSETS = Path(__file__).resolve().parent.parent / "assets"

COLORS = {
    # Surfaces, from the canvas up to what floats over the panels.
    "bg0": "#121315",
    "bg1": "#18191C",
    "bg2": "#1E2023",
    "bg3": "#26282C",
    "bg4": "#2F3237",
    "bg5": "#383B41",
    "selected": "#332C1E",
    # Lines: the divider is decorative, the control border has 3:1 contrast.
    "divider": "#2C2F34",
    "float_border": "#3A3E45",
    "control": "#6E747F",
    # Text.
    "text": "#F2F3F5",
    "text2": "#B4B9C2",
    "text3": "#969CA7",
    "disabled": "#7A818D",
    # Accent: one gold action per panel, and the selection.
    "gold": "#E7BC64",
    "gold_hover": "#F0CC82",
    "gold_press": "#D3A74F",
    "on_gold": "#17181A",
    # States.
    "success": "#7CC79A",
    "success_bg": "#1D3328",
    "warning": "#F2A04B",
    "error": "#FF8F7A",
    "error_bg": "#3A2320",
    "info": "#8FB8E0",
}


def color(name: str) -> str:
    return COLORS[name]


def stylesheet() -> str:
    source = (_ASSETS / "styles" / "dark_theme.qss").read_text(encoding="utf-8")
    # The path goes in last: an «@» in the install folder is not a colour. It is
    # absolute so the icons load whatever folder the program starts from.
    source = re.sub(r"@(?!icons\b)([a-z][a-z0-9_]*)", lambda match: COLORS[match[1]], source)
    return source.replace("@icons", (_ASSETS / "icons").as_posix())
