"""The interface says what is true, and a command does what its label says."""
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from core.project_io import page_key
from test_direct_repairs import wait_for, window  # noqa: F401  (fixture)


def test_start_screen_only_offers_what_works_without_a_chapter(window):
    bar, workspace, tools = window.topbar, window.workspace, window.tool_nav
    assert not workspace.start and tools.isVisible()
    workspace.set_start(True)
    assert not workspace.side.isVisible()
    assert not any(widget.isVisible() for widget in (
        tools, bar.save_button, bar.export_button, bar.focus_button, *bar.history_buttons.values()))
    workspace.set_start(False)
    assert workspace.side.isVisible() and tools.isVisible() and bar.save_button.isVisible()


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


def test_text_effects_and_layers_are_seen_together(window):
    window.tool_nav._select("Texto")
    assert window.text_panel.size.isVisible() and window.effects_panel.sliders[0].isVisible()
    assert window.layers.isVisible()
    window.tool_nav._select("Guión")  # the script is already the list of the boxes
    assert window.script_panel.isVisible() and not window.layers.isVisible()
    window.tool_nav._select("Capas")
    assert window.layers.isVisible() and not window.workspace.dock.isVisible()
    window.tool_nav._select("Procesar")
    assert window.ai_panel.isVisible() and window.layers.isVisible()


def test_an_effect_slider_turns_it_on_sets_it_and_turns_it_off(window):
    effects = window.effects_panel
    effects.set_layer(0, {"stroke_width": 0, "glow_enabled": False})
    sent = []
    effects.effects_changed.connect(sent.append)
    stroke, _shadow, glow = effects.sliders
    stroke.slider.setValue(5)
    assert len(sent) == 1 and sent[-1]["stroke_width"] == 5
    glow.slider.setValue(12)
    assert sent[-1]["glow_enabled"] and sent[-1]["glow_radius"] == 12
    glow.slider.setValue(0)
    assert not sent[-1]["glow_enabled"]
    effects.set_layer(1, {"stroke_width": 3})
    assert stroke.slider.value() == 3 and stroke.number.text() == "3"


def test_alignment_buttons_and_their_saved_value_agree(window):
    panel = window.text_panel
    panel.set_layer(0, {"alignment": "left"})
    choice = panel.alignment_choice
    assert choice.buttons[0].isChecked()
    choice.buttons[2].click()
    assert panel.values()["alignment"] == "right" and not choice.buttons[0].isChecked()


def test_page_arrows_are_only_on_where_there_is_a_page(window):
    shell = window.canvas_shell
    assert not shell.previous_button.isEnabled() and shell.next_button.isEnabled()
    window.next_page()
    wait_for(lambda: window._displayed_page_path == window.project.pages[1].path)
    assert shell.previous_button.isEnabled() and not shell.next_button.isEnabled()
    assert shell.page_label.text() == "2  /  2"


def test_the_script_copies_and_pastes_in_one_place(window):
    window.tool_nav._select("Guión")
    script = window.script_panel
    script.queue_section.set_expanded(True)
    next(a for a in script.copy_menu.actions() if a.text() == "Original de la página").trigger()
    assert "Hi" in QGuiApplication.clipboard().text()
    script.queue_input.setPlainText("1. Uno\n2. Dos\n3. Tres")
    script.btn_distribute.click()
    assert [region["translation"] for region in window.regions[:3]] == ["Uno", "Dos", "Tres"]
    assert not script.btn_clear_queue.isVisible()
    script.queue_input.setPlainText("Para después")
    script.btn_queue.click()
    assert script.btn_clear_queue.isVisible()


def test_the_layers_button_only_exists_when_the_layers_do_not_fit(window):
    layers = window.tool_nav.buttons[-1]
    window.resize(1440, 900)
    QApplication.processEvents()
    assert layers.isHidden() and window.layers.isVisible()
    window.resize(1100, 620)
    QApplication.processEvents()
    assert not layers.isHidden()


def test_styles_do_not_repeat_the_fonts_of_the_project(window):
    panel = window.text_panel
    entry = {"family": "Arial", "file": "", "style": {}}
    panel.set_profiles(["Manga"], "Manga", ["P"], "P", False, {"dialogo": entry, "Narrador": entry})
    assert panel.btn_dialogue.isHidden() and panel.btn_narrator.isHidden()
    assert not panel.btn_shout.isHidden() and not panel.btn_whisper.isHidden()


def test_the_font_of_the_program_is_not_offered_for_lettering(window):
    from PySide6.QtGui import QFontDatabase
    from ui.font_utils import font_families
    from ui.theme import UI_FONT
    assert UI_FONT in QFontDatabase.families()
    assert UI_FONT not in font_families()


def test_the_format_of_the_menu_is_the_one_exported(window):
    assert window._export_format == "PNG"
    window.topbar.export_formats["WEBP"].trigger()
    assert window._export_format == "WEBP"


def test_a_new_tool_panel_clears_and_a_press_leaves_a_wave(window, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    monkeypatch.setenv("KUROPANEL_MOTION", "1")
    window.tool_nav._select("Guión")
    window.tool_nav._select("Texto")
    assert window.tool_panel.currentWidget() is not None and window._panel_veil.isVisible()
    QTest.mousePress(window.script_panel.btn_distribute, Qt.LeftButton)
    assert window.script_panel.btn_distribute._ripple == 1.0
    QTest.mouseRelease(window.script_panel.btn_distribute, Qt.LeftButton)
    wait_for(lambda: not window._panel_veil.isVisible() and not window.script_panel.btn_distribute._ripple)
