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


def _lines(item):
    found, block = [], item.document().begin()
    while block.isValid():
        layout = block.layout()
        for number in range(layout.lineCount()):
            line = layout.lineAt(number)
            found.append(block.text()[line.textStart():line.textStart() + line.textLength()].strip())
        block = block.next()
    return found


def _drag(canvas, start, end, modifiers=None):
    """Drag on the page and return what was shown before and after letting go."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    modifiers = modifiers or Qt.NoModifier
    view = canvas.viewport()
    QTest.mousePress(view, Qt.LeftButton, modifiers, canvas.mapFromScene(QPointF(*start)))
    for step in range(1, 6):
        point = QPointF(canvas.mapFromScene(QPointF(*(a + (b - a) * step / 5 for a, b in zip(start, end)))))
        QApplication.sendEvent(view, QMouseEvent(
            QEvent.MouseMove, point, QPointF(view.mapToGlobal(point.toPoint())), Qt.NoButton, Qt.LeftButton, modifiers))
    def shown():
        item = canvas._text_items[0]
        area = item.mapRectToScene(item.boundingRect())
        return _lines(item), [round(value) for value in (area.x(), area.y(), area.width(), area.height())]
    dragging = shown()
    QTest.mouseRelease(view, Qt.LeftButton, modifiers, canvas.mapFromScene(QPointF(*end)))
    QApplication.processEvents()
    return dragging, shown()


def _balloon_page(window):
    from PySide6.QtGui import QColor, QImage, QPainter
    image = QImage(700, 500, QImage.Format_RGB888)
    image.fill(QColor("#775533"))
    painter = QPainter(image)
    painter.setBrush(QColor("white"))
    painter.drawEllipse(150, 100, 360, 220)
    painter.end()
    canvas = window.canvas_shell.canvas
    canvas.set_image(image)
    canvas.resetTransform()
    region = {
        "id": "g", "x": 200, "y": 150, "width": 260, "height": 120, "text": "Who?",
        "translation": "¿Quién ha cruzado la puerta?", "applied_text": "¿Quién ha cruzado la puerta?",
        "typeset_completed": True, "translation_completed": True, "ocr_checked": True, "style": {},
    }
    window._show_regions([region])
    window._schedule_text_render(immediate=True, indices=[0])
    QApplication.processEvents()
    return canvas


def test_letting_a_corner_go_keeps_what_was_seen(window):
    canvas = _balloon_page(window)
    dragging, dropped = _drag(canvas, (460, 270), (480, 290))
    assert dragging == dropped
    before = canvas._text_items[0].font().pointSize()
    dragging, dropped = _drag(canvas, (480, 290), (520, 330))
    assert dragging == dropped
    # A bigger box never gives smaller letters.
    assert canvas._text_items[0].font().pointSize() >= before
    dragging, dropped = _drag(canvas, (200, 150), (250, 180))
    assert dragging == dropped
    region = canvas._regions[0].region
    # The opposite corner has not moved.
    assert abs(region["x"] + region["width"] - 520) <= 2 and abs(region["y"] + region["height"] - 330) <= 2
    assert not window.regions[0].get("ocr_stale")


def test_ctrl_corner_keeps_the_lines(window):
    canvas = _balloon_page(window)
    lines, size = _lines(canvas._text_items[0]), canvas._text_items[0].font().pointSize()
    dragging, dropped = _drag(canvas, (460, 270), (560, 316), Qt.ControlModifier)
    assert dropped[0] == lines and canvas._text_items[0].font().pointSize() > size
    assert all(abs(a - b) <= 6 for a, b in zip(dragging[1], dropped[1]))


def test_moving_the_first_box_does_not_renumber_the_others():
    from core.typography_manager import TypographyManager
    def order(first_y):
        boxes = [("a", 10, first_y), ("b", 300, 200), ("c", 20, 215)]
        return [box["id"] for box in TypographyManager.ordered(
            [{"id": name, "x": x, "y": y, "width": 100, "height": 60} for name, x, y in boxes])]
    assert {tuple(order(y)) for y in range(0, 60, 3)} == {("a", "c", "b")}


def test_a_side_is_dragged_alone_once_the_box_is_chosen(window):
    canvas = _balloon_page(window)
    canvas.select_regions([0], 0)
    _drag(canvas, (460, 210), (500, 230))
    region = canvas._regions[0].region
    assert (region["y"], region["height"]) == (150, 120)
    assert region["x"] == 200 and abs(region["width"] - 300) <= 2


def test_a_notice_waits_while_it_is_read_and_then_leaves(window, monkeypatch):
    window._toast("Copiado", "Texto listo.")
    toast = window._active_toasts[-1]
    toast._left = 60
    monkeypatch.setattr(toast, "underMouse", lambda: True)
    toast._tick()
    assert toast._left == 60
    monkeypatch.setattr(toast, "underMouse", lambda: False)
    toast._tick(), toast._tick()
    assert toast not in window._active_toasts


def test_the_translator_learns_what_to_write_and_what_not_to(window, monkeypatch):
    monkeypatch.setattr(window.credentials, "get", lambda _provider: "key")
    monkeypatch.setattr(window.translator, "validate", lambda *_args: None)
    window.ai_panel.translate_configuration = lambda: ("Gemini", "gemini-x")
    asked = []

    def translate(texts, provider, model, key, source, target, glossary, prompt, context, *_rest):
        asked.append((prompt, context))
        return {"translations": [f"máquina {number}" for number, _text in enumerate(texts)], "terms": []}

    monkeypatch.setattr(window.translator, "translate_with_context", translate)
    key = window._active_key()
    window.regions = [box("a", text="Brother, wait for me"), box("b", y=400, text="Brother, wait here")]
    window._store_active_regions(window.regions)
    window._show_regions(window.regions)
    window.layers.set_selected_indices([0], 0)
    window.run_translation("one")
    wait_for(lambda: window.regions[0].get("translation") == "máquina 0")
    assert "Correcciones que hizo" not in asked[-1][0]

    set_final_text(window.regions[0], "Hyung, espérame")
    window._store_active_regions(window.regions)
    wait_for(lambda: window.current_task is None)
    window.run_translation("page")
    wait_for(lambda: window.regions[1].get("translation") == "máquina 0")
    prompt, context = asked[-1]
    assert 'NO "máquina 0", SÍ "Hyung, espérame"' in prompt
    assert "→" not in context  # only Qwen-MT learns from pairs
    assert window.regions[0]["translation"] == "Hyung, espérame"

    # Undone by the user: it teaches nothing any more.
    project = window._learning_project()
    assert window.learning.translation_count(project) == 1
    set_final_text(window.page_regions[key][0], "máquina 0")
    window._learn_typesetting()
    assert window.learning.translation_count(project) == 0


def test_forgotten_translations_are_not_learned_back(tmp_path):
    from core.correction_memory import CorrectionMemory
    memory = CorrectionMemory(tmp_path / "c.json")
    region = {"translation_completed": True, "translation": "Hyung",
              "machine_translation": {"source": "형", "text": "Hermano"}}
    memory.learn_translation("p", "1", region)
    assert memory.translation_lessons("p", ["형!"]) == [{"source": "형", "wrong": "Hermano", "right": "Hyung"}]
    assert memory.translation_lessons("p", ["형!"], {"1"}) == []
    memory.save()
    assert CorrectionMemory(tmp_path / "c.json").translation_count("p") == 1
    memory.forget("p")
    memory.learn_translation("p", "1", region)
    assert memory.translation_count("p") == 0
    memory.learn_translation("p", "1", {**region, "translation": "Hermanote"})
    assert memory.translation_count("p") == 1


def test_several_chosen_boxes_move_together(window):
    canvas = _balloon_page(window)
    first = window.regions[0]
    second = {**first, "id": "h", "x": 40, "y": 360, "width": 200, "height": 100}
    locked = {**second, "id": "i", "x": 420, "locked": True}
    window._show_regions([first, second, locked])
    window._schedule_text_render(immediate=True, indices=[0, 1, 2])
    canvas.select_regions([0, 1, 2], 0)
    texts = [item.pos() for item in canvas._text_items]
    _drag(canvas, (330, 210), (360, 235))
    moved = [(region["x"], region["y"]) for region in window.regions]
    dx, dy = moved[0][0] - 200, moved[0][1] - 150
    assert dx > 20 and dy > 15
    assert moved[1] == (40 + dx, 360 + dy) and moved[2] == (420, 360)
    assert canvas._text_items[1].pos() - texts[1] == QPointF(dx, dy)
    assert selected(window) == [0, 1, 2]
    click(window, 0)
    assert selected(window) == [0]


# ---- what the reviews found

def test_a_corner_brought_back_leaves_the_box_as_it_was(window):
    canvas = _balloon_page(window)
    region = canvas._regions[0].region
    before = {name: region.get(name) for name in ("x", "y", "width", "height", "typeset_box_manual", "style")}
    seen = _lines(canvas._text_items[0]), canvas._text_items[0].font().pointSize()
    place = lambda x, y: canvas.mapFromScene(QPointF(x, y))
    QTest.mousePress(canvas.viewport(), Qt.LeftButton, pos=place(460, 270))
    QTest.mouseMove(canvas.viewport(), place(520, 330), delay=10)
    assert region["width"] > 300
    QTest.mouseMove(canvas.viewport(), place(460, 270), delay=10)
    QTest.mouseRelease(canvas.viewport(), Qt.LeftButton, pos=place(460, 270))
    region = canvas._regions[0].region
    assert before == {name: region.get(name) for name in before}
    assert seen == (_lines(canvas._text_items[0]), canvas._text_items[0].font().pointSize())


def test_a_click_after_a_resize_does_not_change_the_size(window):
    canvas = _balloon_page(window)
    canvas.scale(1.37, 1.37)
    for corner in ((473, 281), (487, 299), (501, 311)):
        region = canvas._regions[0].region
        _drag(canvas, (region["x"] + region["width"], region["y"] + region["height"]), corner)
        size = canvas._regions[0].region["width"], canvas._regions[0].region["height"]
        text = canvas._text_items[0]
        QTest.mouseClick(canvas.viewport(), Qt.LeftButton, pos=canvas.mapFromScene(QPointF(330, 200)))
        assert (canvas._regions[0].region["width"], canvas._regions[0].region["height"]) == size
        assert canvas._text_items[0] is text


def test_a_moved_box_without_translation_is_read_again():
    from ui.main_window import MainWindow
    before = box("a", applied_text="Hi", typeset_completed=True, ocr_checked=True)
    after = {**before, "x": 300}
    assert MainWindow._mark_moved_regions_ocr_stale([before], [after]) == 1
    after = {**before, "x": 300, "translation_completed": True}
    assert MainWindow._mark_moved_regions_ocr_stale([before], [after]) == 0


def test_writing_on_the_page_keeps_the_sentence_not_its_lines(window):
    canvas = _balloon_page(window)
    window.regions[0]["style"] = {**window.regions[0]["style"], "text_case": "upper"}
    window._schedule_text_render(immediate=True, indices=[0])
    assert canvas.begin_inline_text_edit(0)
    editor = canvas._inline_editor
    assert "\n" in editor.toPlainText() and "QUIÉN" in editor.toPlainText()
    cursor = editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    editor.setTextCursor(cursor)
    for typed in (" Dime", " la verdad"):
        editor.textCursor().insertText(typed)
        canvas._reflow_inline_text()
        assert editor.textCursor().atEnd()
    canvas.finish_inline_text_edit(commit=True)
    assert window.regions[0]["translation"] == "¿Quién ha cruzado la puerta? Dime la verdad"


def test_the_written_text_behind_what_is_drawn():
    from core.shown_text import edited_pieces, written_pieces
    def after(written, shown, edited):
        return "".join(edited_pieces(written, shown, edited))
    assert after("Es internacional ya", "ES INTER-\nNACIONAL\nYA", "ES INTER-\nNACIONAL\nHOY") == "Es internacional Hoy"
    assert after("Hola tú", "HOLA\nTÚ", "HOLA\n\nTÚ") == "Hola\ntú"
    assert after("bien-hecho", "BIEN-\nHECHO", "BIEN-\nHECHO!") == "bien-hecho!"
    assert after("你好吗", "你\n好\n吗", "你\n好\n吗?") == "你好吗?"
    assert after("a  b", "A\nB", "A\nBc") == "a  bc"
    assert written_pieces("otra", "HOLA") is None and after("otra", "HOLA", "HOLA!") == "HOLA!"


def test_only_a_change_of_words_teaches_the_translator(tmp_path):
    from core.correction_memory import CorrectionMemory
    memory = CorrectionMemory(tmp_path / "c.json")
    region = {"translation_completed": True, "machine_translation": {"source": "Wait", "text": "Espera"}}
    for written in ("ESPERA", "Espera\n", "Wait"):
        memory.learn_translation("p", "1", {**region, "translation": written})
        assert memory.translation_count("p") == 0
    memory.learn_translation("p", "1", {**region, "translation": "Aguarda"})
    assert memory.translation_count("p") == 1


def test_each_translator_gets_the_examples_its_own_way(window):
    project = window._learning_project()
    for number in range(9):
        window.learning.learn_translation(project, str(number), {
            "translation_completed": True, "translation": f"Aguarda {number}",
            "machine_translation": {"source": f"Wait {number}", "text": f"Espera {number}"}})
    recent = "\n".join(f"line {number} → línea {number}" for number in range(20))
    ask = lambda provider: window._with_lessons(provider, "k", [box("z", text="Wait")], "", recent)
    assert ask("DeepL") == ("", recent, 0)
    prompt, context, count = ask("Gemini")
    assert "Aguarda" in prompt and context == recent and count > 0
    memory = window.translator._alibaba_translation_memory(ask("Alibaba Cloud")[1])
    assert len(memory) == 12 and sum("Aguarda" in item["target"] for item in memory) == 6


def test_a_new_original_is_not_a_correction(window):
    region = {"text": "Hi", "translation": "Hola", "translation_completed": True,
              "machine_translation": {"source": "Hi", "text": "Hola"}}
    window._assign_transferred_text(region, {"target": "ocr", "text": "Bye"})
    assert not region["translation_completed"] and "machine_translation" not in region


def test_text_that_fits_on_a_drawing_has_no_warning(window):
    from PySide6.QtGui import QImage
    rng = np.random.default_rng(3)
    noise = np.ascontiguousarray(rng.integers(0, 255, (500, 700, 3), np.uint8))
    canvas = window.canvas_shell.canvas
    canvas.set_image(QImage(noise.data, 700, 500, 2100, QImage.Format_RGB888).copy())
    region = box("n", translation="Hola", applied_text="Hola", style={"font_size": 24, "auto_fit": False})
    window._show_regions([region])
    window._schedule_text_render(immediate=True, indices=[0])
    assert not canvas._regions[0].region["text_overflow"]


def test_the_page_follows_the_window_only_while_it_is_adjusted_to_it(window):
    canvas = window.canvas_shell.canvas
    window.resize(1440, 900)
    QApplication.processEvents()
    canvas.fit_image()
    large = canvas._zoom
    window.resize(1000, 640)
    QApplication.processEvents()
    assert canvas._zoom < large
    canvas.set_zoom(150)
    window.resize(1440, 900)
    QApplication.processEvents()
    assert canvas._zoom == 150


def test_an_error_stays_when_something_else_goes_well(window):
    window.resize(1440, 900)
    for toast in list(window._active_toasts):
        window._remove_toast(toast)
    window._toast("Falló", "algo", kind="error")
    window._toast("Copiado", "uno", kind="success")
    window._toast("Copiado", "dos", kind="success")
    assert [toast.kind for toast in window._active_toasts] == ["error", "success"]
    window.resize(1100, 640)
    window._toast("Copiado", "tres", kind="success")
    window._toast("Copiado", "cuatro", kind="success")
    assert [toast.kind for toast in window._active_toasts] == ["error", "success"]


def test_what_differs_between_chosen_boxes_is_left_blank(window):
    canvas = _balloon_page(window)
    first = window.regions[0]
    second = {**first, "id": "h", "x": 40, "y": 360, "width": 200, "height": 100}
    first["style"] = {**first["style"], "font_weight": 400, "font_size": 20, "auto_fit": False}
    second["style"] = {**first["style"], "font_weight": 700, "font_size": 40}
    window._show_regions([first, second])
    window.layers.set_selected_indices([0, 1], 0)
    canvas.select_regions([0, 1], 0)
    panel = window.text_panel
    assert panel.weight.currentIndex() == -1 and panel.size.lineEdit().text() == ""
    assert not window.effects_panel.layer_label.isVisible()
    panel.italic.setChecked(True)
    window._typography_live_changed(panel.values())
    weights = lambda: [region["style"]["font_weight"] for region in window.regions]
    assert weights() == [400, 700] and [region["style"]["font_size"] for region in window.regions] == [20, 40]
    panel.weight.setCurrentIndex(panel.weight.findData(400))
    window._typography_live_changed(panel.values())
    assert weights() == [400, 400]
