"""Windows are only destroyed in the thread that owns them."""
import gc
import threading
import weakref
from concurrent.futures import ThreadPoolExecutor

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from ui.collector import WindowThreadCollector


@pytest.fixture
def automatic():
    gc.enable()
    yield
    gc.disable()
    gc.unfreeze()


def forgotten_dialog(threads):
    """A closed dialog kept only by a cycle, as Qt signals usually leave it."""
    dialog = QDialog()
    dialog.timer = QTimer(dialog)
    dialog.timer.start(15)
    dialog.itself = dialog
    weakref.finalize(dialog, lambda: threads.append(threading.current_thread()))


def allocate():
    return [[n] for n in range(60_000)]


def test_a_worker_never_destroys_a_window(automatic):
    app = QApplication.instance() or QApplication([])
    collector = WindowThreadCollector(app, interval=20)
    threads = []
    try:
        forgotten_dialog(threads)
        with ThreadPoolExecutor(1) as worker:
            worker.submit(allocate).result()
        assert not threads
        for _ in range(200):
            if threads:
                break
            QTest.qWait(10)
        assert threads == [threading.main_thread()]
        QTest.qWait(40)
    finally:
        collector._timer.stop()
        collector.deleteLater()


def test_older_objects_are_visited_less_often(automatic, monkeypatch):
    app = QApplication.instance() or QApplication([])
    collector = WindowThreadCollector(app, interval=60_000)
    seen = []
    monkeypatch.setattr("ui.collector.gc.collect", seen.append)
    for _ in range(100):
        collector.collect()
    monkeypatch.undo()
    collector._timer.stop()
    collector.deleteLater()
    assert (seen.count(0), seen.count(1), seen.count(2)) == (90, 9, 1)
