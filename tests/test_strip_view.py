"""Editable continuous strip: one live page, neighbours as previews."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import time

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from ui.canvas_view import CanvasView


def app_wait(app, predicate, timeout=8):
    end = time.monotonic() + timeout
    while not predicate() and time.monotonic() < end:
        app.processEvents()
        time.sleep(.01)
    assert predicate()


PAGES = [("a", 800, 1000), ("b", 600, 1200), ("c", 800, 900), ("d", 800, 1000)]


def _image(width, height, color="white"):
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(QColor(color))
    return image


def _strip_canvas(active=1):
    app = QApplication.instance() or QApplication([])
    view = CanvasView()
    view.resize(700, 600)
    view.show()
    requested, previews = [], []
    view.strip_page_requested.connect(requested.append)
    view.strip_previews_requested.connect(previews.append)
    _key, width, height = PAGES[active]
    view.set_image(_image(width, height), (width, height))
    view.set_strip_mode(True, PAGES, active)
    app.processEvents()
    return app, view, requested, previews


def test_neighbours_surround_the_editable_page_and_request_previews():
    app, view, _requested, previews = _strip_canvas(active=1)
    rects = view._strip_rects
    assert 0 in rects and 2 in rects and 1 not in rects
    # Page "b" is 600 px wide: wider neighbours are centred on it.
    assert rects[0].top() == -1000 and rects[0].left() == -100
    assert rects[2].top() == 1200
    scene = view.scene.sceneRect()
    assert scene.top() <= -1000 and scene.bottom() >= 2100
    assert previews and set(previews[-1]) == set(view.strip_neighbour_keys())
    view.set_strip_preview("c", _image(400, 450, "red"))
    child = view._strip_items["c"].childItems()[0]
    assert child.isVisible()
    mapped = child.mapRectToScene(child.boundingRect())
    assert round(mapped.width()) == 800 and round(mapped.height()) == 900
    view.close()


def test_scrolling_past_the_page_hands_editing_to_the_next_page_without_jumping():
    app, view, requested, _previews = _strip_canvas(active=1)
    view.centerOn(300, 1200 + 150)
    app_wait(app, lambda: requested == [2])
    before = view.mapToScene(view.viewport().rect().center())
    old_next = view._strip_rects[2]
    view.set_strip_pages(PAGES, 2)
    view.set_image(_image(800, 900), (800, 900))
    app.processEvents()
    after = view.mapToScene(view.viewport().rect().center())
    assert view.strip_active == 2
    # Same spot of the strip, now expressed in page "c" coordinates.
    assert abs(after.y() - (before.y() - old_next.top())) <= 2
    assert abs(after.x() - (before.x() - old_next.left())) <= 2
    # The page we left is now a neighbour above, showing its last state.
    assert 1 in view._strip_rects and "b" in view._strip_previews
    view.close()


def test_neighbour_click_switches_page_and_never_draws_a_box_there():
    app, view, requested, _previews = _strip_canvas(active=1)
    view.centerOn(300, 1150)
    app.processEvents()
    point = view.mapFromScene(QPointF(300, 1250))
    from PySide6.QtTest import QTest
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, point)
    assert requested and requested[-1] == 2
    assert not view._regions
    view.close()


def test_watermarks_and_new_boxes_stay_inside_the_active_page():
    app, view, _requested, _previews = _strip_canvas(active=1)
    page = view._image_scene_rect()
    assert view.scene.sceneRect().height() > page.height()
    view._draw_origin = QPointF(500, 1100)
    view._drawing_item = view._new_region(page.adjusted(500, 1100, 0, 0))
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent
    target = view.mapFromScene(QPointF(700, 1180))
    event = QMouseEvent(QEvent.MouseMove, QPointF(target), QPointF(view.viewport().mapToGlobal(target)),
                        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    view.mouseMoveEvent(event)
    assert page.contains(view._drawing_item.rect())
    view.close()


def test_leaving_strip_restores_single_page_scene():
    app, view, _requested, _previews = _strip_canvas(active=0)
    view.set_strip_mode(False)
    assert not view._strip_items
    assert view.scene.sceneRect() == view._image_scene_rect()
    view.close()
