"""Short, optional animations shared by the interface.

State always changes at once; only its drawing takes a moment. With motion off
(Windows «Efectos de animación» disabled, low-resource profile, no real screen)
every animation jumps to its final value.
"""
from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from typing import Callable

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QVariantAnimation
from PySide6.QtWidgets import QApplication, QScrollBar, QWidget

UNLIMITED = 16777215  # QWIDGETSIZE_MAX


def spring(_bounce: float = 0.0) -> QEasingCurve:
    """The curve of iOS and macOS: leaves at once and takes its time to settle.

    It is the cubic (0.32, 0.72, 0, 1) their sheets and controls use; nothing
    goes past its place.
    """
    curve = QEasingCurve(QEasingCurve.BezierSpline)
    curve.addCubicBezierSegment(QPointF(0.32, 0.72), QPointF(0.0, 1.0), QPointF(1.0, 1.0))
    return curve
_low_resources = False


def set_low_resources(enabled: bool) -> None:
    global _low_resources
    _low_resources = bool(enabled)


def _system_allows() -> bool:
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        enabled = ctypes.c_int(1)
        # SPI_GETCLIENTAREAANIMATION: the accessibility switch for animations.
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
        return bool(enabled.value)
    except (AttributeError, OSError):
        return True


def motion_enabled() -> bool:
    forced = os.environ.get("KUROPANEL_MOTION")
    if forced is not None:
        return forced == "1"
    if _low_resources or QApplication.platformName() in {"offscreen", "minimal"}:
        return False
    return _system_allows()


def animate(
    owner: QObject, key: str, start: float, end: float, duration: int,
    apply: Callable[[float], None], finished: Callable[[], None] | None = None,
    curve: QEasingCurve.Type | QEasingCurve = QEasingCurve.OutCubic,
) -> None:
    """Drive ``apply`` from start to end, replacing the animation with that key."""
    running: dict[str, QVariantAnimation] = owner.__dict__.setdefault("_motions", {})
    previous = running.pop(key, None)
    if previous is not None:
        previous.stop()
        previous.deleteLater()
    if start == end or not motion_enabled():
        apply(end)
        if finished is not None:
            finished()
        return
    animation = QVariantAnimation(owner)
    animation.setStartValue(float(start))
    animation.setEndValue(float(end))
    animation.setDuration(duration)
    animation.setEasingCurve(curve)
    animation.valueChanged.connect(lambda value: apply(float(value)))

    def done() -> None:
        if running.get(key) is animation:
            del running[key]
        animation.deleteLater()
        if finished is not None:
            finished()

    animation.finished.connect(done)
    running[key] = animation
    apply(start)
    animation.start()


def stop(owner: QObject, key: str) -> None:
    animation = owner.__dict__.get("_motions", {}).pop(key, None)
    if animation is not None:
        animation.stop()
        animation.deleteLater()


@contextmanager
def gliding(bar: QScrollBar):
    """Whatever scrolls inside travels there; the wheel or a drag takes over."""
    stop(bar, "glide")
    start = bar.value()
    yield
    target = bar.value()
    if target == start or not bar.isVisible() or not motion_enabled():
        return
    if not hasattr(bar, "_glide_at"):
        # Any other value is somebody else scrolling, Qt itself included.
        bar.valueChanged.connect(lambda value: value != bar._glide_at and stop(bar, "glide"))

    def travel(value: float) -> None:
        bar._glide_at = round(value)
        bar.setValue(bar._glide_at)

    animate(bar, "glide", start, target, 180, travel)


def reveal(owner: QObject, body: QWidget, expanded: bool) -> None:
    """Show or hide the body of a section; only opening it is animated."""
    stop(owner, "reveal")
    body.setMaximumHeight(UNLIMITED)
    opening = expanded and body.isHidden()
    body.setVisible(expanded)
    parent = body.parentWidget()
    if not opening or parent is None or not parent.isVisible() or not motion_enabled():
        return
    height = body.sizeHint().height()
    layout = body.layout()
    if layout is not None and layout.hasHeightForWidth():
        height = layout.heightForWidth(max(1, parent.contentsRect().width()))
    animate(
        owner, "reveal", 0, height, 140,
        lambda value: body.setMaximumHeight(int(value)),
        lambda: body.setMaximumHeight(UNLIMITED),
    )
