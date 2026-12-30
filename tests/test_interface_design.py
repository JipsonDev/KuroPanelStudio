"""The visual system: tokens, optional motion and what must not change with it."""
import os
import re
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from ui import motion
from ui.ai_panel import AIOptionsPanel
from ui.tool_nav import ToolNav
from ui.theme import COLORS, stylesheet
from ui.widgets.controls import (
    CollapsibleSection, ElidedText, ModernButton, SmoothProgressBar, StatusBadge, ToastNotification,
)


@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


@pytest.fixture
def moving(monkeypatch):
    monkeypatch.setenv("KUROPANEL_MOTION", "1")


@pytest.fixture
def still(monkeypatch):
    monkeypatch.setenv("KUROPANEL_MOTION", "0")


def _contrast(first: str, second: str) -> float:
    def light(value: str) -> float:
        parts = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((light(first), light(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_stylesheet_has_every_token_and_icon():
    sheet = stylesheet()
    assert "@" not in re.sub(r"/\*.*?\*/", "", sheet, flags=re.S)
    icons = re.findall(r'url\("([^"]+)"\)', sheet)
    assert icons and all(Path(path).is_file() for path in icons)


def test_text_is_readable_on_every_surface():
    for surface in ("canvas", "bg0", "bg1", "bg2", "bg3", "bg4", "selected"):
        for text in ("text", "text2", "text3"):
            assert _contrast(COLORS[text], COLORS[surface]) >= 4.5, (text, surface)
    assert _contrast(COLORS["on_accent"], COLORS["accent"]) >= 4.5
    assert _contrast(COLORS["accent_text"], COLORS["selected"]) >= 4.5
    assert _contrast(COLORS["control"], COLORS["bg2"]) >= 3


def test_without_motion_everything_lands_at_once(app, still):
    seen = []
    motion.animate(app, "test", 0, 10, 500, seen.append, lambda: seen.append("end"))
    assert seen == [10, "end"]


def test_low_resource_profile_turns_motion_off(app, monkeypatch):
    monkeypatch.delenv("KUROPANEL_MOTION", raising=False)
    monkeypatch.setattr(motion.QApplication, "platformName", staticmethod(lambda: "windows"))
    monkeypatch.setattr(motion, "_system_allows", lambda: True)
    monkeypatch.setattr(motion, "_low_resources", False)
    assert motion.motion_enabled()
    motion.set_low_resources(True)
    assert not motion.motion_enabled()


def test_section_state_changes_before_its_drawing(app, moving):
    host = QWidget()
    layout = QVBoxLayout(host)
    section = CollapsibleSection("Ajustes")
    section.body_layout.addWidget(ModernButton("Uno"))
    layout.addWidget(section)
    host.show()
    app.processEvents()
    section.header.click()
    assert section.is_expanded()
    section.header.click()
    assert not section.is_expanded()
    section.header.click()
    QTest.qWait(260)
    # Free again, or a later row inside would be cut.
    assert section.body.maximumHeight() == motion.UNLIMITED
    host.close()


def test_progress_reports_the_real_value_while_it_glides(app, moving):
    bar = SmoothProgressBar()
    bar.show()
    bar.setRange(0, 100)
    bar.setValue(60)
    assert bar.value() == 60 and bar._shown < 0.6
    QTest.qWait(320)
    assert bar._shown == pytest.approx(0.6)
    bar.setRange(0, 0)
    assert bar._loop.isActive()
    bar.hide()
    assert not bar._loop.isActive()


def test_tool_and_mode_markers_follow_the_selection(app, still):
    nav = ToolNav()
    nav.show()
    app.processEvents()
    nav.set_tool("Texto")
    button = next(item for item in nav.buttons if item.tool_name == "Texto")
    assert nav._thumb.toRect() == button.geometry()
    nav.close()
    panel = AIOptionsPanel()
    panel.resize(330, 600)
    panel.show()
    panel.mode_buttons["clean"].click()
    app.processEvents()
    app.processEvents()
    assert panel.mode_selector._thumb.toRect() == panel.mode_buttons["clean"].geometry()
    panel.close()


def test_keyboard_focus_shows_a_ring_and_a_click_does_not(app):
    button = ModernButton("Abrir")
    button.show()
    button.setFocus(Qt.MouseFocusReason)
    app.processEvents()
    assert not button._ring
    button.clearFocus()
    button.setFocus(Qt.TabFocusReason)
    app.processEvents()
    assert button._ring
    button.close()


def test_long_names_keep_their_whole_text(app):
    label = ElidedText("Un nombre de capa bastante largo para esta fila")
    label.resize(60, 20)
    label.show()
    app.processEvents()
    assert label.text().endswith("esta fila")
    label.close()


def test_notice_keeps_its_place_if_the_layout_moves_it(app, moving):
    parent = QWidget()
    parent.resize(500, 400)
    toast = ToastNotification("Hecho", "Detalle del aviso", parent, "success")
    parent.show()
    toast.fit(240)
    toast.place(10, 200)
    toast.show()
    toast.enter()
    toast.place(10, 120)
    QTest.qWait(260)
    assert (toast.x(), toast.y()) == (10, 120)
    parent.close()


def test_status_badge_ends_without_leftover_colour(app, moving):
    badge = StatusBadge("D")
    badge.show()
    badge.flash()
    QTest.qWait(340)
    assert badge._flash == 0
    badge.close()


def test_install_folder_with_an_at_sign_is_not_read_as_a_colour(monkeypatch, tmp_path):
    import shutil
    from ui import theme

    copy = tmp_path / "j@bob x" / "assets"
    shutil.copytree(theme._ASSETS / "styles", copy / "styles")
    monkeypatch.setattr(theme, "_ASSETS", copy)
    assert "j@bob x/assets/icons/" in theme.stylesheet()


def test_keyboard_ring_survives_a_trip_to_another_window(app):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent
    from ui.widgets.controls import ModernButton

    button = ModernButton("Guardar")
    for reason, ring in (
        (Qt.TabFocusReason, True), (Qt.ActiveWindowFocusReason, True), (Qt.MouseFocusReason, False),
    ):
        button.focusInEvent(QFocusEvent(QEvent.FocusIn, reason))
        assert button._ring is ring
        button.focusOutEvent(QFocusEvent(QEvent.FocusOut, reason))


def test_status_line_reserves_room_for_the_indented_text(app):
    from ui.widgets.controls import StatusLine

    line = StatusLine("●  Agrega la API key del proveedor en Configuración")
    assert line.heightForWidth(1000) < line.heightForWidth(120)
    assert line.text().startswith("●  ")


def test_header_fits_and_its_title_never_touches_the_buttons(app):
    from ui.topbar import TopBar

    bar = TopBar()
    bar.set_document("Capítulo con un nombre bastante largo  ·  0123.png")
    bar.setStyleSheet(stylesheet())
    bar.show()
    for width in range(720, 1601, 40):
        bar.adapt_to_width(width)
        bar.resize(width, bar.height())
        app.processEvents()
        if bar.document.isVisible():
            assert bar.document.x() > bar.history_buttons["redo"].geometry().right(), width
            assert bar.document.geometry().right() < bar.focus_button.x(), width
        assert bar.layout().sizeHint().width() <= width
    bar.close()


def test_active_tool_slides_even_if_its_icon_changes_the_layout(app, moving):
    nav = ToolNav()
    nav.show()
    app.processEvents()
    app.processEvents()
    start = nav._thumb.y()
    nav.buttons[-1].click()
    app.processEvents()
    assert nav._thumb.y() < nav.buttons[-1].y()
    QTest.qWait(420)  # the slide is a spring of 260 ms
    assert nav._thumb.y() == nav.buttons[-1].y() > start
    nav.close()
