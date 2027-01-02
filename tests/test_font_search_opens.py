"""Typing in the font field shows the matches, and choosing one applies that one."""
import os
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox

from ui.font_utils import best_font_match, configure_searchable_font_combo
from ui.text_panel import TextOptionsPanel

FAMILIES = ("Arial", "CC Wild Words", "Segoe UI", "Wild Crazy", "Wild Words")


@pytest.fixture
def combo():
    app = QApplication.instance() or QApplication([])
    box = QComboBox()
    with patch("ui.font_utils.font_families", return_value=FAMILIES):
        configure_searchable_font_combo(box, "Segoe UI")
    box.show()
    box.activateWindow()
    box.lineEdit().setFocus()
    app.processEvents()
    box.lineEdit().selectAll()
    yield box
    box.lineEdit().completer().popup().hide()
    box.close()


def shown(box):
    model = box.lineEdit().completer().popup().model()
    return [str(model.data(model.index(row, 0), Qt.DisplayRole)) for row in range(model.rowCount())]


def test_typing_opens_the_matches_and_leaves_the_cursor_in_the_field(combo):
    popup = combo.lineEdit().completer().popup()
    QTest.keyClicks(combo.lineEdit(), "wi")
    assert popup.isVisible()
    QTest.keyClicks(popup, "ld")  # with the list open the keys go through it
    assert combo.lineEdit().text() == "wild"
    assert shown(combo) == ["Wild Crazy", "Wild Words", "CC Wild Words"]
    QTest.keyClicks(popup, "zz")
    assert not popup.isVisible()


def test_enter_on_a_match_chooses_that_row_and_shows_its_name(combo):
    popup = combo.lineEdit().completer().popup()
    chosen = []
    combo.activated.connect(lambda _index: chosen.append(combo.currentText()))
    QTest.keyClicks(combo.lineEdit(), "wild")
    QTest.keyClick(popup, Qt.Key_Down)
    QTest.keyClick(popup, Qt.Key_Down)
    QTest.keyClick(popup, Qt.Key_Return)
    assert combo.currentText() == "Wild Words"
    assert chosen and set(chosen) == {"Wild Words"}
    assert combo.model().rowCount() == len(FAMILIES)


def test_the_preview_is_the_first_match_of_the_list(combo):
    assert best_font_match(combo.model(), "wild") == "Wild Crazy"
    assert best_font_match(combo.model(), "wild words") == "Wild Words"
    assert best_font_match(combo.model(), "") == "Segoe UI"


def test_going_back_to_the_font_it_had_is_a_change_after_looking_at_others():
    _app = QApplication.instance() or QApplication([])
    panel = TextOptionsPanel()
    panel.set_layer(0, {"font_family": "Segoe UI"})
    seen = []
    panel.style_changed.connect(lambda style: seen.append(panel.take_changes(style)))
    panel._emit_live_font_preview("Arial")
    panel._emit_style()
    assert seen[0]["font_family"] == "Arial"
    assert seen[1]["font_family"] == "Segoe UI"
    panel._emit_style()
    assert "font_family" not in seen[2]
