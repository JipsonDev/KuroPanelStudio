"""Going from box to box, and never doing again what is already done."""
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core.chapter_review import chapter_issues, merge_cleaning, uncleaned_regions
from core.project_io import page_key
from core.region_merge import merge_regions
from test_direct_repairs import click, selected, wait_for, window  # noqa: F401  (fixture)
from ui.export_review_dialog import ExportReviewDialog
from ui.region_navigation import set_final_text


def box(region_id, x=100, y=100, **values):
    return {"id": region_id, "x": x, "y": y, "width": 300, "height": 160, "text": "Hi", **values}


def second_page(window, *regions):
    key = page_key(window.project.pages[1])
    window.page_regions[key] = list(regions)
    return key


def patch_at(x, y, kind="automatic", size=40):
    return {"id": f"{kind}{x}", "x": x, "y": y, "kind": kind, "layer": kind,
            "pixels": np.zeros((size, size, 3), np.uint8), "mask": np.full((size, size), 255, np.uint8)}


def current_id(window):
    return window.regions[window.layers.current_index()]["id"]


def wheel(widget):
    centre = QPointF(widget.rect().center())
    event = QWheelEvent(centre, widget.mapToGlobal(centre), QPoint(0, 0), QPoint(0, -120), Qt.NoButton,
                        Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)


# ---- what is already done

def test_a_translation_written_by_hand_is_not_sent_again(window):
    window._script_text_edited("r0", "Buenas")
    assert window.regions[0]["translation_completed"]
    window._script_text_edited("r0", "")
    assert not window.regions[0]["translation_completed"]


def test_correcting_the_original_in_the_text_is_not_a_translation():
    region = {"text": "你好吗"}
    set_final_text(region, "你好")
    assert not region["translation_completed"]
    set_final_text(region, "¿Cómo estás?")
    assert region["translation_completed"]


def test_only_boxes_without_automatic_cleaning_are_missing():
    regions = [box("a"), box("b", y=400), box("c", y=700)]
    result = {"patches": [patch_at(200, 150), patch_at(200, 450, "paint"), patch_at(200, 670)]}
    # A brush stroke is not a cleaning, and the patch above «c» only grazes it.
    assert [region["id"] for region in uncleaned_regions(regions, result)] == ["b", "c"]


def test_new_cleaning_keeps_the_brush_and_the_other_boxes():
    previous = {"patches": [patch_at(200, 150), patch_at(210, 160, "paint"), patch_at(200, 450)]}
    result = {"patches": [patch_at(220, 170)], "targets": [box("a")]}
    kept = merge_cleaning(previous, result)["patches"]
    assert [patch["id"] for patch in kept] == ["paint210", "automatic200", "automatic220"]


def test_cleaning_the_chapter_only_sends_what_is_missing(window):
    first = page_key(window.project.pages[0])
    second = second_page(window, box("z"))
    window.clean_results[first] = {"patches": [patch_at(200, 120), patch_at(200, 360), patch_at(10, 10, "paint")]}
    with patch.object(window, "_start_task") as start:
        window.clean_chapter()
    sent = {}
    with patch.object(window.cleaner, "clean", lambda path, regions, *_a: sent.update(
            {str(path): [region["id"] for region in regions]}) or {"patches": [], "targets": []}):
        results = start.call_args.args[0](lambda *_a: None, lambda: False)
    assert sent == {first: ["r2"], second: ["z"]}
    window._show_chapter_cleaning(results)
    assert len(window.clean_results[first]["patches"]) == 3


# ---- one box, everywhere

def test_a_line_of_the_script_chooses_its_box(window):
    window.tool_nav._select("Guión")
    QApplication.processEvents()
    card = window.script_panel._cards["r2"]
    QTest.mouseClick(card, Qt.LeftButton, Qt.NoModifier, QPoint(6, 6))
    assert selected(window) == [2] and card.property("active")
    window.activateWindow()
    QApplication.processEvents()
    window.script_panel._cards["r1"].focus_editor()
    QApplication.processEvents()
    assert selected(window) == [1]


def test_box_and_row_light_up_together_without_choosing(window):
    window.tool_nav._select("Capas")
    before = selected(window)
    window._layer_row_hovered(2, True)
    assert [item._linked for item in window.canvas_shell.canvas._regions] == [False, False, True]
    window._layer_row_hovered(2, False)
    assert not any(item._linked for item in window.canvas_shell.canvas._regions)
    window._box_hovered("r1")
    rows = [window.layers.layers.itemWidget(window.layers.layers.item(row)) for row in range(3)]
    assert [bool(row._link) for row in rows] == [False, True, False]
    window._box_hovered("")
    assert not any(row._link for row in rows) and selected(window) == before


def test_search_goes_through_the_chapter_and_starts_again(window):
    second = second_page(window, box("z", translation="Adiós", applied_text="Adiós"))
    window.regions[1]["applied_text"] = "Adiós"
    window._script_search_next("adiós", False, False, "chapter")
    assert current_id(window) == "r1"
    assert window.script_panel.replace_feedback.text() == "Página 1 · caja 02 · 1 de 2"
    window._script_search_next("adiós", False, False, "chapter")
    wait_for(lambda: window._active_key() == second and window._pending_region is None)
    assert current_id(window) == "z"
    window._script_search_next("adiós", False, False, "chapter")
    wait_for(lambda: window._pending_region is None and window.regions and current_id(window) == "r1")


def test_search_counts_the_box_where_it_starts(window):
    window._layer_selected(0)
    window._script_search_next("hola", False, False, "page")
    assert current_id(window) == "r0"
    window._script_search_next("hola", False, False, "page")
    assert current_id(window) == "r1"


def test_tab_writes_in_the_next_box_and_the_next_page(window):
    second = second_page(window, box("hidden", visible=False), box("z", y=400))
    canvas = window.canvas_shell.canvas
    canvas.begin_inline_text_edit(1)
    canvas._inline_editor.setPlainText("Escrito")
    QTest.keyClick(canvas, Qt.Key_Tab)
    assert window.regions[1]["translation"] == "Escrito" and canvas._inline_editor_index == 2
    QTest.keyClick(canvas, Qt.Key_Tab)
    wait_for(lambda: window._active_key() == second and canvas._inline_editor is not None)
    assert canvas._inline_editor_index == 1
    QTest.keyClick(canvas, Qt.Key_Tab)  # nothing further: the box stays chosen
    assert canvas._inline_editor is None and selected(window) == [1]
    canvas.begin_inline_text_edit(1)
    QTest.keyClick(canvas, Qt.Key_Backtab)
    wait_for(lambda: window._active_key() != second and canvas._inline_editor is not None)
    assert canvas._inline_editor_index == 2
    canvas.finish_inline_text_edit(commit=False)


def test_another_page_opened_first_drops_the_trip(window):
    second = second_page(window, box("z"))
    window._go_to_region(second, "z")
    window._set_page(0)
    assert window._pending_region is None


def test_correcting_the_ocr_keeps_a_translation_and_replaces_a_copy(window):
    window.tool_nav._select("Guión")
    window.regions[1].update(translation="Hi", applied_text="Hi", ocr_stale=True)
    window._sync_script_panel()
    for region_id in ("r0", "r1"):
        card = window.script_panel._cards[region_id]
        card.edit_source()
        card.source_editor.setPlainText("Hey")
        QTest.keyClick(card.source_editor, Qt.Key_Return, Qt.ControlModifier)
        card._end_source_edit(True)
        assert card.orig_box.text() == "Hey" and card.source_editor is None
    assert [region["text"] for region in window.regions] == ["Hey", "Hey", "Hi"]
    assert window.regions[0]["applied_text"] == "Hola"
    assert window.regions[1]["applied_text"] == "Hey" and not window.regions[1]["ocr_stale"]
    window.undo()
    assert window.regions[1]["text"] == "Hi"


def test_escape_leaves_the_original_as_it_was(window):
    window.tool_nav._select("Guión")
    card = window.script_panel._cards["r0"]
    card.edit_source()
    card.source_editor.setPlainText("Otra cosa")
    QTest.keyClick(card.source_editor, Qt.Key_Escape)
    assert card.orig_box.text() == "Hi" and window.regions[0]["text"] == "Hi"


# ---- joining

def test_joined_boxes_cover_both_and_read_in_order():
    first = box("a", translation="Uno", translation_completed=True, style={"font_size": 30}, text_overflow=True)
    second = box("b", x=350, y=200, text="Ho", translation="dos", translation_completed=True)
    merged = merge_regions([first, second])
    assert (merged["x"], merged["y"], merged["width"], merged["height"]) == (100, 100, 550, 260)
    assert merged["id"] == "a" and merged["text"] == "Hi\nHo" and merged["translation"] == "Uno dos"
    assert merged["translation_completed"] and not merged["ocr_stale"] and "text_overflow" not in merged
    second.update(translation="", applied_text="Ho", translation_completed=False)
    assert merge_regions([first, second])["translation"] == ""


def test_joining_is_one_step_that_undo_takes_back(window):
    window._merge_region_ids(["r1", "r0"])
    assert [region["id"] for region in window.regions] == ["r0", "r2"]
    assert window.regions[0]["height"] == 400 and selected(window) == [0]
    window.undo()
    assert [region["id"] for region in window.regions] == ["r0", "r1", "r2"]


def test_a_locked_box_is_not_joined_but_can_be_chosen(window):
    window._layer_lock_changed(1, True)
    window._merge_layers([0, 1])
    assert len(window.regions) == 3
    click(window, 1)
    assert selected(window) == [1]


def test_right_click_keeps_what_was_chosen(window):
    click(window, 0)
    click(window, 1, Qt.ControlModifier)
    canvas = window.canvas_shell.canvas
    centre = canvas.mapFromScene(canvas._regions[1].sceneBoundingRect().center())
    QTest.mousePress(canvas.viewport(), Qt.RightButton, Qt.NoModifier, centre)
    QTest.mouseRelease(canvas.viewport(), Qt.RightButton, Qt.NoModifier, centre)
    assert selected(window) == [0, 1]


# ---- before exporting

def test_review_lists_what_is_missing_and_ignores_steps_nobody_started():
    pages = [("1", [box("a", translation="Hola"), box("b", text_overflow=True)], {"patches": [patch_at(0, 0)]}),
             ("2", [box("c", translation="Hola")], None), ("3", [], None)]
    assert chapter_issues(pages) == {"translation": [("1", "b")], "cleaning": [("2", "c")], "overflow": [("1", "b")]}
    assert chapter_issues([("1", [box("a")], None)]) == {}


def test_review_offers_the_first_place_of_each_problem(window):
    dialog = ExportReviewDialog({"translation": [("k", "b"), ("k", "c")]}, window)
    dialog.show_buttons["translation"].click()
    assert dialog.place == ("k", "b") and dialog.result() == ExportReviewDialog.Rejected
    assert set(dialog.show_buttons) == {"translation"}


def test_exported_folder_opens_from_the_notice(window, tmp_path):
    window._exported_to = tmp_path
    window._task_completed([], "Exportación del capítulo", "Listo", None)
    toast = window._active_toasts[-1]
    with patch("ui.region_navigation.QDesktopServices.openUrl", return_value=True) as opened:
        toast.action_triggered.emit()
    assert opened.call_args.args[0].toLocalFile() == tmp_path.as_posix() and toast not in window._active_toasts


# ---- small answers

def test_the_wheel_scrolls_the_panel_instead_of_changing_the_text(window):
    window.tool_nav._select("Texto")
    QApplication.processEvents()
    panel, effects = window.text_panel, window.effects_panel
    before = (panel.size.value(), panel.family.currentText(), effects.sliders[0].slider.value())
    window.canvas_shell.canvas.setFocus()
    for field in (panel.size, panel.family, effects.sliders[0].slider):
        wheel(field)
    assert (panel.size.value(), panel.family.currentText(), effects.sliders[0].slider.value()) == before


def test_a_slider_goes_where_it_is_clicked_and_back_to_neutral(window):
    window.tool_nav._select("Texto")
    QApplication.processEvents()
    slider = window.effects_panel.sliders[0].slider
    slider.setValue(0)
    QTest.mouseClick(slider, Qt.LeftButton, Qt.NoModifier, QPoint(slider.width() - 8, slider.height() // 2))
    assert slider.value() >= slider.maximum() - 1
    QTest.mouseDClick(slider, Qt.LeftButton, Qt.NoModifier, QPoint(slider.width() // 2, slider.height() // 2))
    assert slider.value() == 0


def test_save_shows_that_there_are_changes(window):
    window._dirty = False
    assert window.topbar.save_button._dot == 0
    window._dirty = True
    assert window.topbar.save_button._dot == 1 and "sin guardar" in window.topbar.save_button.toolTip()
    window._dirty = False
    assert window.topbar.save_button._dot == 0


def test_copy_answers_on_its_button_and_keeps_the_count(window):
    window.tool_nav._select("Guión")
    count = window.script_panel.stats_label.text()
    window.script_panel._copy_full_script()
    assert window.script_panel.btn_copy_all.is_confirming()
    assert window.script_panel.stats_label.text() == count


def test_a_filter_without_pages_says_so_and_can_be_cleared(window):
    images = window.images_panel
    images.search.setText("nada")
    assert images.no_matches.window() is window
    assert images.no_matches.isVisible() and not images.list.isVisible()
    images.no_matches.cleared.emit()
    assert images.list.isVisible() and not images.no_matches.isVisible()
