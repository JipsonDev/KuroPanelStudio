"""Stretching a box stays fluid when its text is slow to compose."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from time import sleep

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ui.canvas_view import CanvasView


def test_a_slow_text_does_not_hold_every_step_and_ends_composed_for_the_final_size():
    app = QApplication.instance() or QApplication([])
    canvas = CanvasView()
    canvas.resize(700, 500)
    image = QImage(600, 400, QImage.Format_RGB888)
    image.fill(255)
    canvas.set_image(image)
    region = {"id": "slow", "x": 80, "y": 90, "width": 320, "height": 170,
              "applied_text": "Un texto largo que tarda en componerse cada vez que cambia la caja.",
              "style": {"font_family": "Arial", "font_size": 30, "auto_fit": True, "balloon_fit": True}}
    canvas.set_regions([region])
    canvas.add_text([region["applied_text"]], [region])
    canvas.show()
    app.processEvents()
    compose, composed = canvas._make_text_item, []

    def slow(text, box):
        sleep(.06)
        composed.append((box["width"], box["height"]))
        return compose(text, box)

    canvas._make_text_item = slow
    start = canvas.mapFromScene(QPointF(400, 260))
    QTest.mousePress(canvas.viewport(), Qt.LeftButton, pos=start)
    for step in range(1, 9):
        QTest.mouseMove(canvas.viewport(), canvas.mapFromScene(QPointF(400 - step * 12, 260 - step * 4)))
    box = canvas._regions[0].region
    assert box["width"] < 250  # the box followed every step
    assert len(composed) < 8  # the text did not
    end = canvas.mapFromScene(QPointF(400 - 96, 260 - 32))
    QTest.mouseRelease(canvas.viewport(), Qt.LeftButton, pos=end)
    app.processEvents()
    assert composed[-1] == (box["width"], box["height"])
    assert canvas._text_items[0].data(0) == (box["width"], box["height"])
    canvas.close()
