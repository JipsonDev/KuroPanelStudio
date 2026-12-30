"""Small answers of the interface: what is done, what is pending, the page as it was."""
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from test_direct_repairs import wait_for
from test_open_chapter import empty_window  # noqa: F401 - fixture
from ui.script_panel import DialogueScriptCard
from ui.task_progress import TaskProgress
from ui.widgets.controls import LiveButton, StepButton


@pytest.fixture
def chapter(empty_window, tmp_path):  # noqa: F811
    folder = tmp_path / "cap"
    folder.mkdir()
    Image.new("RGB", (200, 300), "white").save(folder / "1.png")
    empty_window.load_chapter_folder(folder)
    wait_for(lambda: empty_window._displayed_page_path is not None and empty_window.task_progress._owner is None)
    return empty_window


def box(**extra):
    return {"id": "a", "x": 20, "y": 20, "width": 80, "height": 40, "text": "", **extra}


def test_each_step_shows_when_the_page_has_it(chapter):
    window = chapter
    key = window._active_key()
    buttons = window.ai_panel.mode_buttons
    assert not any(button.done() for button in buttons.values())
    window.page_regions[key] = [box(text="你好")]
    window._refresh_page_statuses()
    assert buttons["ocr"].done() and not buttons["translation"].done() and not buttons["clean"].done()
    assert buttons["ocr"].toolTip() == "Texto leído en esta página"
    window.page_regions[key] = [box(text="你好", translation="Hola")]
    window.clean_results[key] = {"patches": [{
        "x": 0, "y": 0, "pixels": np.zeros((2, 2, 3), np.uint8), "mask": np.full((2, 2), 255, np.uint8),
        "kind": "automatic", "id": "p",
    }], "targets": [], "runtime": "cpu"}
    window._refresh_page_statuses()
    assert all(button.done() for button in buttons.values())
    window.page_regions[key] = []
    window._refresh_page_statuses()
    assert not buttons["ocr"].done() and buttons["ocr"].toolTip() == "Cambiar al modo OCR"


def test_holding_o_shows_the_page_as_it_was_and_letting_go_brings_the_work_back(chapter):
    window = chapter
    canvas = window.canvas_shell.canvas
    canvas.set_regions([box(text="a")])
    canvas.setFocus()
    shown = [item.isVisible() for item in canvas._regions]
    assert shown == [True]
    QApplication.sendEvent(canvas, QKeyEvent(QEvent.KeyPress, Qt.Key_O, Qt.NoModifier, "o"))
    assert canvas._peeking and not canvas._regions[0].isVisible() and not canvas._clean_clip_item.isVisible()
    assert not window.canvas_shell.peek_label.isHidden()
    # Keys that repeat while held change nothing.
    QApplication.sendEvent(canvas, QKeyEvent(QEvent.KeyPress, Qt.Key_O, Qt.NoModifier, "o", True))
    QApplication.sendEvent(canvas, QKeyEvent(QEvent.KeyRelease, Qt.Key_O, Qt.NoModifier, "o", True))
    assert canvas._peeking
    QApplication.sendEvent(canvas, QKeyEvent(QEvent.KeyRelease, Qt.Key_O, Qt.NoModifier, "o"))
    assert not canvas._peeking and canvas._regions[0].isVisible() and canvas._clean_clip_item.isVisible()
    assert window.canvas_shell.peek_label.isHidden()
    canvas.peek_original(True)
    canvas.set_image_layer_state("clean", visible=True)  # a change arriving while held
    assert not canvas._clean_clip_item.isVisible()
    canvas.set_regions([])  # the page changed with the key down
    canvas.peek_original(False)
    assert not canvas._peeking


def test_the_script_marks_what_has_no_translation_and_drops_the_obvious_role(chapter):
    window = chapter
    key = window._active_key()
    regions = [box(id="a", text="你好"), box(id="b", text="再见", translation="Adiós", font_role="Grito")]
    window.script_panel.set_regions(regions)
    first, second = window.script_panel._cards["a"], window.script_panel._cards["b"]
    assert first.badge.property("pending") is True and first.badge.toolTip() == "Sin traducir"
    assert not second.badge.property("pending")
    assert first.role_label.isHidden() and not second.role_label.isHidden()
    assert key is not None


def test_an_error_is_read_before_its_sentence():
    _app = QApplication.instance() or QApplication([])
    bar = TaskProgress()
    bar.resize(600, 34)
    bar.start("OCR")
    bar.show()
    bar.finish(error="401 unauthorized")
    row = bar.layout().itemAt(0).layout()
    order = [row.itemAt(index).widget() for index in range(row.count())]
    assert order.index(bar.alert_icon) < order.index(bar.label)
    assert bar.property("state") == "error" and bar.alert_icon.isVisible()
    bar.close()


def test_layers_take_what_the_tool_leaves_empty_until_dragged(chapter):
    window = chapter
    window.resize(1440, 900)
    QApplication.processEvents()
    workspace = window.workspace
    workspace._share_side()
    dock, layers = workspace.side.sizes()
    assert layers > workspace.LAYERS_SHARE  # more than the fixed share of before
    assert dock >= workspace._panel_need() - 2  # and the tool still fits without scrolling
    workspace.side.setSizes([dock + 100, layers - 100])
    workspace._remember_layers_height()
    workspace._share_side()
    assert abs(workspace.side.sizes()[1] - (layers - 100)) <= 2


def test_step_and_live_buttons_keep_their_state():
    _app = QApplication.instance() or QApplication([])
    step = StepButton()
    step.set_done(True)
    assert step.done() and step._mark == 1.0
    step.set_done(False)
    assert step._mark == 0.0
    live = LiveButton("Photoshop", "send-out")
    live.set_state("live")
    assert live.state() == "live" and live.property("live") == "live"
    live.set_state("nonsense")
    assert live.state() == "live"
    live.set_state("idle")
    assert live._breath == 0.0
