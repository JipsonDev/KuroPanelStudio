"""The interface says what is true, and a command does what its label says."""
from PySide6.QtGui import QGuiApplication

from core.project_io import page_key
from test_direct_repairs import window  # noqa: F401  (fixture)


def test_start_screen_only_offers_what_works_without_a_chapter(window):
    bar, workspace = window.topbar, window.workspace
    assert not workspace.start and bar.navigation.isVisible()
    workspace.set_start(True)
    assert not workspace.dock.isVisible()
    assert not any(widget.isVisible() for widget in (
        bar.navigation, bar.save_button, bar.export_button, bar.focus_button, *bar.history_buttons.values()))
    workspace.set_start(False)
    assert workspace.dock.isVisible() and bar.navigation.isVisible() and bar.save_button.isVisible()


def test_replace_reaches_the_other_pages_of_the_chapter(window):
    first, second = (page_key(page) for page in window.project.pages)
    window.page_regions[second] = [{"id": "z", "x": 10, "y": 10, "width": 90, "height": 60, "text": "Hi",
                                    "translation": "Hola", "applied_text": "Hola"}]
    window._script_replace_all("Hola", "Adiós", True, False, "page")
    assert window.page_regions[second][0]["translation"] == "Hola"
    window._script_replace_all("Hola", "Adiós", True, False, "chapter")
    assert window.page_regions[second][0]["translation"] == "Adiós"
    assert [region["translation"] for region in window.regions] == ["Adiós"] * 3
    assert "1 reemplazo" in window.script_panel.replace_feedback.text()


def test_pasting_translations_never_touches_the_ocr(window):
    QGuiApplication.clipboard().setText("1. Uno\n2. Dos\n3. Tres")
    window.paste_distributed_text()
    assert [region["text"] for region in window.regions] == ["Hi"] * 3
    assert [region["translation"] for region in window.regions] == ["Uno", "Dos", "Tres"]
    window.paste_distributed_text("ocr")
    assert [region["text"] for region in window.regions] == ["Uno", "Dos", "Tres"]


def test_another_tool_puts_the_brush_down(window):
    window.tool_nav._select("Procesar")
    window._set_brush_mode("paint")
    assert window.canvas_shell.canvas.brush_mode == "paint"
    window.tool_nav._select("Texto")
    assert window.canvas_shell.canvas.brush_mode is None


def test_watermark_is_applied_only_once_there_is_a_png(window):
    from ui.watermark_dialog import WatermarkDialog
    dialog = WatermarkDialog({}, window)
    assert not any(button.isEnabled() for button in dialog.apply_buttons)
    dialog._load_png(window.project.pages[0].path)
    assert all(button.isEnabled() for button in dialog.apply_buttons)
