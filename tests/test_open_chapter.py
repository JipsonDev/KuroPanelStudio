"""Opening a chapter with the real window, by every way there is."""
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog

from test_direct_repairs import wait_for
from ui.main_window import MainWindow


@pytest.fixture
def chapter(tmp_path):
    folder = tmp_path / "capitulo"
    folder.mkdir()
    for number in (1, 2, 10):
        Image.fromarray(np.full((400, 300, 3), 200, np.uint8)).save(folder / f"{number}.png")
    return folder


@pytest.fixture
def empty_window(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    with (patch.object(MainWindow, "_offer_recovery"), patch.object(MainWindow, "_import_legacy_profiles_async"),
          patch.object(MainWindow, "_warm_up_models"), patch.object(MainWindow, "_check_for_updates"),
          patch.object(MainWindow, "ASK_BEFORE_DISCARD", False),
          patch("ui.main_window.ProjectSelectionDialog") as selector):
        selector.return_value.exec.return_value = QDialog.Accepted
        selector.return_value.selected_project.return_value = ("Manhwas", "Obra")
        window = MainWindow()
        window.resize(1366, 768)
        window.show()
        yield window
        window.close()


def drop(widget, *paths):
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
    enter = QDragEnterEvent(QPoint(20, 20), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(widget, enter)
    assert enter.isAccepted()
    event = QDropEvent(QPointF(20, 20), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(widget, event)
    assert event.isAccepted()


def names(window):
    return [page.name for page in window.project.pages]


def test_images_dropped_on_the_start_screen_are_loaded(empty_window, chapter):
    drop(empty_window.canvas_shell.welcome, chapter / "1.png", chapter / "2.png")
    wait_for(lambda: names(empty_window) == ["1.png", "2.png", "10.png"])
    wait_for(lambda: empty_window._displayed_page_path == chapter / "1.png")
    assert empty_window.canvas_shell.canvas.isVisible()


def test_a_folder_dropped_with_a_chapter_open_replaces_it(empty_window, chapter, tmp_path):
    drop(empty_window, chapter)
    wait_for(lambda: len(empty_window.project.pages) == 3)
    other = tmp_path / "otro"
    other.mkdir()
    Image.new("RGB", (200, 300), "white").save(other / "a.jpg")
    drop(empty_window.canvas_shell.canvas.viewport(), other)
    wait_for(lambda: names(empty_window) == ["a.jpg"])


def test_the_open_button_loads_a_folder(empty_window, chapter):
    with patch.object(QFileDialog, "getExistingDirectory", return_value=str(chapter)):
        empty_window.open_chapter()
    wait_for(lambda: len(empty_window.project.pages) == 3)


def test_a_psd_is_opened(empty_window, tmp_path):
    PSDImage = pytest.importorskip("psd_tools").PSDImage
    source = tmp_path / "pagina.psd"
    PSDImage.frompil(Image.new("RGB", (120, 160), "white")).save(source)
    with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(source)], "")):
        empty_window.open_psd_files()
    wait_for(lambda: names(empty_window) == ["pagina.psd"])


def test_a_saved_project_is_opened_again(empty_window, chapter, tmp_path):
    drop(empty_window, chapter)
    wait_for(lambda: len(empty_window.project.pages) == 3)
    target = tmp_path / "obra.mseproj"
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
        empty_window.save_project()
    assert Path(target).is_file()
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "")):
        empty_window.open_project()
    wait_for(lambda: names(empty_window) == ["1.png", "2.png", "10.png"])
