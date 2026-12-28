"""Colour tokens and the stylesheet built from them.

The stylesheet writes ``@name`` instead of a colour, and painted widgets read
the same names here, so a surface or an accent changes in one place.
"""
from __future__ import annotations

import re
from pathlib import Path

_ASSETS = Path(__file__).resolve().parent.parent / "assets"

COLORS = {
    # Grey room, white panels: the page sits on the darker grey of the canvas.
    "canvas": "#DADFE8",
    "bg0": "#F5F7FA",
    "bg1": "#E9ECF1",
    "bg2": "#FFFFFF",
    "bg3": "#EDF0F5",
    "bg4": "#E3E8F0",
    "bg5": "#CDD4DF",
    "selected": "#E4ECFF",
    # Lines: the divider is decorative, the control border has 3:1 contrast.
    "divider": "#E1E5EC",
    "float_border": "#CBD2DD",
    "control": "#8791A3",
    # Text.
    "text": "#1B2230",
    "text2": "#4F5A6E",
    "text3": "#566175",
    "disabled": "#8F98A8",
    # Accent: one blue action per panel, and the selection.
    "accent": "#1D56E8",
    "accent_hover": "#3B6FF2",
    "accent_press": "#1746C4",
    "on_accent": "#FFFFFF",
    # States.
    "success": "#0B7343",
    "success_bg": "#DDF3E7",
    "warning": "#9A4C00",
    "error": "#B92C17",
    "error_bg": "#FCE4DF",
    "info": "#1D56E8",
}


def color(name: str) -> str:
    return COLORS[name]


def stylesheet() -> str:
    source = (_ASSETS / "styles" / "theme.qss").read_text(encoding="utf-8")
    # The path goes in last: an «@» in the install folder is not a colour. It is
    # absolute so the icons load whatever folder the program starts from.
    source = re.sub(r"@(?!icons\b)([a-z][a-z0-9_]*)", lambda match: COLORS[match[1]], source)
    return source.replace("@icons", (_ASSETS / "icons").as_posix())
