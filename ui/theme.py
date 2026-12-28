"""Colour tokens and the stylesheet built from them.

The stylesheet writes ``@name`` instead of a colour, and painted widgets read
the same names here, so a surface or an accent changes in one place.
"""
from __future__ import annotations

import re
from pathlib import Path

_ASSETS = Path(__file__).resolve().parent.parent / "assets"

COLORS = {
    # White chrome from edge to edge around a grey table: only the page has colour.
    "canvas": "#D4D5DA",
    "bg0": "#FFFFFF",
    "bg1": "#F6F6F8",
    "bg2": "#FFFFFF",
    "bg3": "#F1F1F4",
    "bg4": "#E8E8EC",
    "bg5": "#DCDCE2",
    "selected": "#E9EFFE",
    # Lines: dividers are decorative, a field has its own, and what is small and
    # has to be found (a box to tick, a switch) uses the 3:1 control line.
    "divider": "#E4E4E9",
    "float_border": "#D3D4DA",
    "line_field": "#C3C5CE",
    "page_edge": "#B4B6BF",
    "control": "#80838E",
    # Text.
    "text": "#17181C",
    "text2": "#4B4E57",
    "text3": "#565963",
    "disabled": "#9A9DA7",
    # Accent: one filled blue action per panel; the selection is a pale blue.
    "accent": "#2456D8",
    "accent_hover": "#1D49BD",
    "accent_press": "#173D9E",
    "on_accent": "#FFFFFF",
    # States.
    "success": "#0B6B40",
    "success_bg": "#E3F4EA",
    "success_line": "#2E9E6B",
    "warning": "#8A4600",
    "error": "#B3261E",
    "error_bg": "#FCE9E7",
    "info": "#2456D8",
}


def color(name: str) -> str:
    return COLORS[name]


def stylesheet() -> str:
    source = (_ASSETS / "styles" / "theme.qss").read_text(encoding="utf-8")
    # The path goes in last: an «@» in the install folder is not a colour. It is
    # absolute so the icons load whatever folder the program starts from.
    source = re.sub(r"@(?!icons\b)([a-z][a-z0-9_]*)", lambda match: COLORS[match[1]], source)
    return source.replace("@icons", (_ASSETS / "icons").as_posix())
