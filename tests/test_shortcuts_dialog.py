"""«?» lists what the keys really do."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from test_open_chapter import empty_window  # noqa: F401 - fixture
from ui.shortcuts_dialog import ShortcutsDialog


def test_rows_come_from_the_real_actions(empty_window):
    rows = {label: (group, keys) for group, label, keys in empty_window.shortcut_rows()}
    assert rows["Guardar proyecto"] == ("General", ("Ctrl+S",))
    assert rows["Rehacer"][1] == ("Ctrl+Y", "Ctrl+Shift+Z")
    assert rows["Página siguiente"] == ("Lienzo", ("Av Pág",))
    assert rows["Tampón de clonar"] == ("Retoque", ("S",))
    assert rows["Atajos de teclado"][1] == ("?", "F1")
    for action in empty_window.actions():
        if action.shortcuts():
            assert action.text() in rows


def test_the_key_opens_it_and_closes_it(empty_window):
    window = empty_window
    window.activateWindow()
    window.setFocus()
    window.open_shortcuts()
    dialog = window._shortcuts_dialog
    assert dialog is not None and dialog.isVisible()
    window.open_shortcuts()
    assert not dialog.isVisible()
    menu = [action.text() for action in window.topbar.app_menu.actions()]
    assert "Atajos de teclado…" in menu


def test_search_narrows_rows_and_hides_empty_groups():
    _app = QApplication.instance() or QApplication([])
    dialog = ShortcutsDialog([("General", "Guardar proyecto", ("Ctrl+S",)), ("Retoque", "Pincel de color", ("P",))])
    dialog.show()
    dialog.search.setText("pincel")
    shown = [text for row, text in dialog.rows if not row.isHidden()]
    assert shown and all("pincel" in text for text in shown)
    titles = {heading.text(): heading.isVisible() for heading, _ in dialog.headings}
    assert titles["Retoque"] and not titles["General"]
    dialog.search.setText("save project")  # the English name finds it too
    assert [text for row, text in dialog.rows if not row.isHidden() and "guardar" in text]
    dialog.search.setText("zzzz")
    assert dialog.none.isVisible()
    dialog.none.cleared.emit()
    assert dialog.search.text() == "" and not dialog.none.isVisible()
    dialog.close()
