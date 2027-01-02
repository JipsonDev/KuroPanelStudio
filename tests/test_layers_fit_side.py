"""The rows of the images at the end of Capas stay in sight in small windows."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from time import monotonic
from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from core.project_manager import Page
from ui.main_window import MainWindow


def pump(seconds: float) -> None:
    end = monotonic() + seconds
    while monotonic() < end:
        QApplication.processEvents()


@pytest.mark.parametrize("size", [(1100, 680), (1366, 768), (1920, 1080)])
def test_layers_and_image_rows_fit_without_scrolling(tmp_path, monkeypatch, size):
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    Image.fromarray(np.full((3000, 800, 3), 255, np.uint8)).save(tmp_path / "a.png")
    pages = [Page("a.png", tmp_path / "a.png", 800, 3000)]
    with (patch.object(MainWindow, "_offer_recovery"), patch.object(MainWindow, "_import_legacy_profiles_async"),
          patch.object(MainWindow, "_warm_up_models"), patch.object(MainWindow, "_check_for_updates"),
          patch.object(MainWindow, "ASK_BEFORE_DISCARD", False)):
        window = MainWindow()
        window.resize(*size)
        window.show()
        window.project.pages = pages
        window.images_panel.refresh_pages(pages)
        window._set_page(0)
        pump(1.0)
        window._show_regions([
            {"id": f"r{n}", "x": 100, "y": 300 + 350 * n, "width": 300, "height": 160,
             "text": "Hi", "applied_text": "Hola"} for n in range(7)])
        window.tool_nav.set_tool("Texto", emit=True)
        window.layers.layers.setCurrentRow(1)
        pump(1.0)
        # the cleaned image and its patches arrive later, with the panel already laid out
        window.layers.set_image_layers(True, True, {}, {"automatic": 7})
        pump(0.4)
        assert window.layers.clean_layer.isVisible()
        scroll = window.workspace.layers_scroll
        assert scroll.isVisible()
        assert scroll.verticalScrollBar().maximum() == 0
        original = window.layers.original_layer
        assert original.isVisible()
        bottom = original.mapTo(window, original.rect().bottomLeft()).y()
        assert bottom <= window.height()
        window.close()


def test_click_on_a_layer_row_brings_its_box_to_the_middle(tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    Image.fromarray(np.full((6000, 800, 3), 255, np.uint8)).save(tmp_path / "a.png")
    pages = [Page("a.png", tmp_path / "a.png", 800, 6000)]
    with (patch.object(MainWindow, "_offer_recovery"), patch.object(MainWindow, "_import_legacy_profiles_async"),
          patch.object(MainWindow, "_warm_up_models"), patch.object(MainWindow, "_check_for_updates"),
          patch.object(MainWindow, "ASK_BEFORE_DISCARD", False)):
        window = MainWindow()
        window.resize(1366, 768)
        window.show()
        window.project.pages = pages
        window.images_panel.refresh_pages(pages)
        window._set_page(0)
        pump(1.0)
        window._show_regions([
            {"id": f"r{n}", "x": 100, "y": 300 + 1100 * n, "width": 300, "height": 160,
             "text": "Hi", "applied_text": "Hola"} for n in range(5)])
        canvas = window.canvas_shell.canvas
        canvas.resetTransform()
        canvas.scale(1.0, 1.0)
        pump(0.3)
        box = canvas._regions[3]
        rect = box.mapRectToScene(box.rect())
        # the box only just in sight, at the lower edge of the view
        seen = canvas.mapToScene(canvas.viewport().rect()).boundingRect()
        canvas.centerOn(rect.center().x(), rect.top() + 40 - seen.height() / 2)
        pump(0.3)
        row = window.layers.layers.itemWidget(window.layers.layers.item(3))
        QTest.mouseClick(row, Qt.LeftButton, Qt.NoModifier, row.rect().center())
        pump(0.5)
        seen = canvas.mapToScene(canvas.viewport().rect()).boundingRect()
        assert seen.contains(rect)
        assert abs(seen.center().y() - rect.center().y()) < seen.height() * 0.2
        window.close()
