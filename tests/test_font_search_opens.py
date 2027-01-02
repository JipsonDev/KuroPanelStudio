"""Typing in the font field shows the matches without opening the menu first."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox

from ui.font_utils import configure_searchable_font_combo, font_families


def test_typing_a_name_opens_the_list_with_the_matches():
    app = QApplication.instance() or QApplication([])
    families = font_families()
    target = next(name for name in families if len(name) >= 4 and name[:1].isalpha())
    combo = QComboBox()
    configure_searchable_font_combo(combo, families[0])
    combo.show()
    combo.activateWindow()
    combo.lineEdit().setFocus()
    app.processEvents()
    combo.lineEdit().selectAll()
    QTest.keyClicks(combo.lineEdit(), target[:2])
    app.processEvents()
    assert combo.view().isVisible()
    # the rest of the name is typed with the list open and still narrows it
    QTest.keyClicks(combo.view(), target[2:4])
    app.processEvents()
    assert combo.lineEdit().text().casefold() == target[:4].casefold()
    shown = [str(combo.model().data(combo.model().index(row, 0), Qt.DisplayRole))
             for row in range(combo.model().rowCount())]
    assert shown and all(target[:4].casefold() in name.casefold() for name in shown)
    combo.hidePopup()
    combo.close()
