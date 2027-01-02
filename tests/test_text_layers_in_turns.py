"""Changing many boxes at once does not hold the window, and ends the same."""
import copy
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontDatabase, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from ui.canvas_view import CanvasView
from ui.font_utils import MANY_FAMILIES, FontFamilyLoader, load_font_families_when_idle


def _canvas(count=5):
    app = QApplication.instance() or QApplication([])
    canvas = CanvasView()
    canvas.resize(700, 500)
    image = QImage(600, 1200, QImage.Format_RGB888)
    image.fill(255)
    canvas.set_image(image)
    regions = [{"id": f"r{n}", "x": 60, "y": 40 + n * 200, "width": 300, "height": 150,
                "applied_text": f"Texto número {n} que ocupa varias líneas de su caja.",
                "style": {"font_family": "Arial", "font_size": 30, "auto_fit": True, "balloon_fit": True}}
               for n in range(count)]
    canvas.set_regions(regions)
    canvas.add_text([region["applied_text"] for region in regions], regions)
    app.processEvents()
    return app, canvas, regions


def _drawn(canvas):
    return [(item.toPlainText(), item.font().family(), item.font().pointSize(), item.font().stretch(),
             item.pos().x(), item.pos().y()) for item in canvas._text_items]


def _restyle(regions):
    for region in regions:
        region["style"] = {**region["style"], "font_family": "Courier New", "font_size": 22}
    return [region["applied_text"] for region in regions]


def test_the_active_box_changes_first_and_the_rest_end_as_composed_from_scratch():
    app, canvas, regions = _canvas()
    lines = _restyle(regions)
    canvas.TEXT_FRAME_SECONDS = 0  # one box in each turn
    canvas.update_text_layers(range(5), lines, regions, first=3)
    families = [item.font().family() for item in canvas._text_items]
    assert families == ["Arial", "Arial", "Arial", "Courier New", "Arial"]
    assert canvas.text_layers_waiting
    QTest.qWait(150)
    assert not canvas.text_layers_waiting
    ended = _drawn(canvas)
    fresh = copy.deepcopy(regions)
    for region in fresh:
        region.pop("balloon_layout_snapshot", None)
    canvas.add_text([""] * 5, fresh)
    canvas.add_text(lines, fresh)
    assert ended == _drawn(canvas)
    canvas.close()


def test_a_later_change_or_reading_the_result_never_loses_a_waiting_box():
    app, canvas, regions = _canvas()
    lines = _restyle(regions)
    canvas.TEXT_FRAME_SECONDS = 0
    canvas.update_text_layers(range(5), lines, regions, first=0)
    regions[4]["style"] = {**regions[4]["style"], "font_family": "Times New Roman"}
    canvas.update_text_layers([4], lines, regions, first=4)
    assert canvas._text_items[4].font().family() == "Times New Roman"
    canvas.finish_text_layers()
    assert not canvas.text_layers_waiting
    assert [item.font().family() for item in canvas._text_items] == ["Courier New"] * 4 + ["Times New Roman"]
    canvas.update_text_layers(range(5), _restyle(regions), regions, first=0)
    canvas.add_text(lines[:2], regions[:2])  # another page replaces what was waiting
    QTest.qWait(80)
    assert len(canvas._text_items) == 2 and not canvas.text_layers_waiting
    canvas.close()


def test_font_families_load_in_slices_only_where_a_name_needs_it(monkeypatch):
    app = QApplication.instance() or QApplication([])
    owner, asked = QWidget(), []
    monkeypatch.setattr(QFontDatabase, "families", staticmethod(lambda *a: ["Arial", "Impact"]))
    assert load_font_families_when_idle(owner, 0) is None
    monkeypatch.setattr(QFontDatabase, "families", staticmethod(lambda *a: ["Arial", "[z] Rara", "Impact"]))
    monkeypatch.setattr(QFontDatabase, "styles", staticmethod(lambda family: asked.append(family) or []))
    loader = load_font_families_when_idle(owner, 0)
    assert isinstance(loader, FontFamilyLoader) and not asked
    QTest.qWait(120)
    assert sorted(asked) == ["Arial", "Impact"] and loader.finished
    owner.deleteLater()


def test_many_fonts_load_beforehand_even_without_a_bracketed_name(monkeypatch):
    """A missing letter, like the first Chinese one, goes through all of them."""
    app = QApplication.instance() or QApplication([])
    owner, asked = QWidget(), []
    names = [f"Fuente {number}" for number in range(MANY_FAMILIES)]
    monkeypatch.setattr(QFontDatabase, "families", staticmethod(lambda *a: names))
    monkeypatch.setattr(QFontDatabase, "styles", staticmethod(lambda family: asked.append(family) or []))
    loader = load_font_families_when_idle(owner, 0)
    QTest.qWait(200)
    assert loader.finished and sorted(asked) == sorted(names)
    owner.deleteLater()
