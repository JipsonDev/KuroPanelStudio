"""Fewer clicks: mask tools, several boxes, the project font and the notices."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from time import monotonic
from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from core.page_reviewer import PageReview
from core.project_manager import Page
from ui.main_window import MainWindow


def wait_for(condition, seconds=8):
    end = monotonic() + seconds
    while not condition() and monotonic() < end:
        QApplication.processEvents()
    assert condition()


@pytest.fixture
def window(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    pages = []
    for name in ("a.png", "b.png"):
        Image.fromarray(np.full((800, 800, 3), 255, np.uint8)).save(tmp_path / name)
        pages.append(Page(name, tmp_path / name, 800, 800))
    with (patch.object(MainWindow, "_offer_recovery"), patch.object(MainWindow, "_import_legacy_profiles_async"),
          patch.object(MainWindow, "_warm_up_models"), patch.object(MainWindow, "_check_for_updates"),
          patch.object(MainWindow, "ASK_BEFORE_DISCARD", False)):
        window = MainWindow()
        window.resize(1366, 768)
        window.show()
        window.project.pages = pages
        window.images_panel.refresh_pages(pages)
        window._set_page(0)
        wait_for(lambda: window._displayed_page_path == pages[0].path)
        window._show_regions([
            {"id": f"r{number}", "x": 100, "y": 60 + 240 * number, "width": 300, "height": 160,
             "text": "Hi", "applied_text": "Hola"} for number in range(3)
        ])
        yield window
        window.close()


def click(window, index, modifier=Qt.NoModifier):
    canvas = window.canvas_shell.canvas
    centre = canvas.mapFromScene(canvas._regions[index].sceneBoundingRect().center())
    QTest.mouseClick(canvas.viewport(), Qt.LeftButton, modifier, centre)
    QApplication.processEvents()


def selected(window):
    return [index for index, item in enumerate(window.canvas_shell.canvas._regions) if item.isSelected()]


def stroke(window, start, end, modifier=Qt.NoModifier):
    canvas = window.canvas_shell.canvas
    first, last = (canvas.mapFromScene(QPointF(*point)) for point in (start, end))
    if modifier:
        QTest.keyPress(canvas.viewport(), Qt.Key_Alt)
    QTest.mousePress(canvas.viewport(), Qt.LeftButton, modifier, first)
    QTest.mouseMove(canvas.viewport(), last)
    QTest.mouseRelease(canvas.viewport(), Qt.LeftButton, modifier, last)
    if modifier:
        QTest.keyRelease(canvas.viewport(), Qt.Key_Alt)
    QApplication.processEvents()


def test_ctrl_click_selects_several_boxes_and_deletes_none(window):
    click(window, 2)
    click(window, 0, Qt.ControlModifier)
    assert selected(window) == [0, 2] and len(window.regions) == 3
    assert window.layers.current_index() == 0  # the panels show the box just added
    click(window, 2, Qt.ControlModifier)
    click(window, 0, Qt.ControlModifier)
    assert selected(window) == [0]  # one box always stays selected


def preview(window):
    mask = np.zeros((60, 200), np.uint8)
    mask[10:50, 10:190] = 255
    window._show_mask_preview(window._active_key(), window.project.active_page.path, {
        "entries": [{"x": 150, "y": 100, "mask": mask, "target": {"x": 100, "y": 60, "width": 300, "height": 160}}],
        "masked_pixels": 7200,
    })


def test_a_mask_is_added_to_removed_from_undone_and_dropped_on_the_page(window):
    canvas, panel = window.canvas_shell.canvas, window.ai_panel
    preview(window)
    assert canvas.brush_mode == "mask" and panel.mask_add_button.isChecked()

    def pixels():
        return window._pending_clean_plan["plan"]["masked_pixels"]

    stroke(window, (200, 200), (300, 200))
    added = pixels()
    assert added > 7200
    stroke(window, (180, 130), (300, 130), Qt.AltModifier)
    assert pixels() < added and canvas.brush_mode == "mask"
    window.undo()
    assert pixels() == added
    window.undo()
    assert pixels() == 7200
    panel.mask_erase_button.click()
    assert canvas.brush_mode == "mask_erase" and not panel.mask_add_button.isChecked()
    with patch.object(window.cleaner, "clean_prepared", return_value={"patches": []}) as clean:
        QTest.keyClick(canvas, Qt.Key_Return)
        wait_for(lambda: window.current_task is None)
    assert clean.call_count == 1
    preview(window)
    QTest.keyClick(canvas, Qt.Key_Escape)
    assert window._pending_clean_plan is None and canvas.brush_mode is None


def test_leaving_the_page_puts_down_a_brush_nobody_chose(window):
    preview(window)
    window._set_page(1)
    assert window.canvas_shell.canvas.brush_mode is None


def test_project_font_is_at_the_top_of_text(window):
    panel = window.text_panel
    panel.set_profiles(["M"], "M", ["Obra"], "Obra", False, {"Diálogo": {"family": "Arial"}})
    assert not panel.font_role.isHidden() and panel.choose_project_button.isHidden()
    assert not panel.profile_section.isAncestorOf(panel.font_role)
    panel.set_profiles(["M"], "", [], "", False, {})
    assert panel.font_role.isHidden() and not panel.choose_project_button.isHidden()
    panel.choose_project_button.click()
    assert panel.profile_section.header.isChecked()


@pytest.mark.parametrize("width", [1366, 1100])
def test_notices_leave_the_tabs_the_page_and_the_main_action_free(window, width):
    window.resize(width, 720)
    QApplication.processEvents()
    window._toast("Uno", "Primero")
    window._toast("Dos", "Segundo")
    panel = window.ai_panel

    def area(widget):
        return QRect(widget.mapTo(window, QPoint(0, 0)), widget.size())

    for toast in window._active_toasts:
        for widget in (panel.mode_selector, panel.action_footer, window.canvas_shell.canvas):
            assert not area(toast).intersects(area(widget))
        assert window.rect().contains(area(toast))


def test_a_review_problem_opens_its_page_and_box(window):
    second = window.project.pages[1]
    window.page_regions[str(second.path)] = [
        {"id": "x", "x": 10, "y": 10, "width": 90, "height": 90, "applied_text": "a"},
        {"id": "y", "x": 300, "y": 400, "width": 200, "height": 100, "applied_text": "b"},
    ]
    problem = {"kind": "overflow", "severity": "low", "region_id": "y", "box": 2, "x": 300, "y": 400, "width": 200,
               "height": 100, "explanation": "Toca el borde."}
    window._show_page_review({str(second.path): PageReview([problem], 1)}, {"input": 0, "output": 0})
    row = window._review_dialog.rows[0]
    row.show_button.click()
    wait_for(lambda: window._displayed_page_path == second.path and window.layers.current_index() == 1)
    row.solved_button.click()
    assert window._review_dialog.rows == []


def test_a_review_without_a_key_asks_for_it_and_sends_nothing(window, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with patch("ui.main_window.QMessageBox.exec"), patch.object(window, "_start_task") as start:
        window.review_pages(chapter=False)
    assert not start.called


def test_strokes_survive_escape_a_busy_app_and_a_failed_cleaning(window):
    canvas = window.canvas_shell.canvas
    preview(window)
    stroke(window, (200, 200), (300, 200))
    pixels = window._pending_clean_plan["plan"]["masked_pixels"]
    QTest.keyClick(canvas, Qt.Key_Escape)
    assert window._pending_clean_plan is None
    window.undo()
    assert window._pending_clean_plan["plan"]["masked_pixels"] == pixels
    window.current_task = object()
    window.apply_clean_mask_preview()
    window.current_task = None
    assert window._pending_clean_plan is not None
    with patch.object(window.cleaner, "clean_prepared", side_effect=RuntimeError("DirectML")):
        window.apply_clean_mask_preview()
        wait_for(lambda: window.current_task is None)
    assert window._pending_clean_plan["plan"]["masked_pixels"] == pixels and canvas.brush_mode == "mask"


def test_undoing_the_only_stroke_leaves_nothing_to_apply(window):
    applied = {"id": "p", "x": 120, "y": 80, "kind": "clean", "pixels": np.full((60, 200, 3), 255, np.uint8),
               "mask": np.full((60, 200), 255, np.uint8), "target": {"x": 100, "y": 60, "width": 300, "height": 160}}
    window.clean_results[window._active_key()] = {"patches": [applied]}
    window._set_brush_mode("mask")
    stroke(window, (150, 120), (250, 180))
    assert window._pending_clean_plan is not None
    window.undo()
    assert window._pending_clean_plan is None


def test_long_tasks_do_not_pull_the_user_back_to_their_page(window):
    window._start_task(lambda *_: {"accepted": False}, "Reentrenamiento de la IA de borrado", "",
                       window._mask_model_trained, page_bound=False)
    window._set_page(1)
    wait_for(lambda: window.current_task is None)
    assert window.project.active_index == 1


def test_reaching_enough_masks_is_announced_once(window):
    with (patch("ui.main_window.sample_ids", return_value=["m"] * 30), patch.object(window, "_toast") as toast):
        window._training_samples_saved()
        window._training_samples_saved()
    assert toast.call_count == 1 and window.ai_panel.train_mask_button.isEnabled()


def test_a_ready_mask_does_not_take_the_keyboard_from_someone_typing(window):
    window._sidebar_changed("Páginas")
    window.activateWindow()
    field = window.images_panel.findChild(QLineEdit)
    field.setFocus()
    QApplication.processEvents()
    assert QApplication.focusWidget() is field
    preview(window)
    assert QApplication.focusWidget() is field


def test_boxes_with_different_fonts_can_all_take_the_one_shown_first(window):
    window.text_panel.set_profiles(["M"], "M", ["O"], "O", False, {
        "Diálogo": {"family": "Arial"}, "Grito": {"family": "Arial"}})
    window.regions[0]["font_role"], window.regions[1]["font_role"] = "Grito", "Diálogo"
    click(window, 0)
    click(window, 1, Qt.ControlModifier)
    combo, chosen = window.text_panel.font_role, []
    assert combo.currentIndex() == -1
    window.text_panel.font_role_selected.connect(lambda alias, *_: chosen.append(alias))
    combo.setCurrentIndex(1)
    assert chosen == ["Diálogo"] and {window.regions[index]["font_role"] for index in (0, 1)} == {"Diálogo"}
