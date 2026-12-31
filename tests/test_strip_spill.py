"""A text box that crosses the join between two pages of a strip is drawn on both."""
import numpy as np
from PIL import Image

from core.chapter_strip import ChapterStrip
from core.project_io import page_key
from core.project_manager import Page
from core.seam_balloons import SPILLED_KEY, spilled_regions, with_spilled


def _box(**changes):
    box = {"id": "a", "x": 100, "y": 350, "width": 200, "height": 100, "visible": True,
           "applied_text": "HOLA", "style": {"font_size": 20}}
    box.update(changes)
    return box


PAGES = [("one", 400, 400), ("two", 300, 500), ("three", 400, 400)]


def test_box_past_the_bottom_is_copied_into_the_next_page_coordinates():
    regions = {"one": [_box()], "two": [], "three": []}
    copies = spilled_regions(PAGES, 1, regions)
    # 400 px down, and 50 px left: the pages are centred on each other.
    assert [(c["x"], c["y"], c[SPILLED_KEY]) for c in copies] == [(50, -50, True)]
    assert spilled_regions(PAGES, 2, regions) == []
    assert SPILLED_KEY not in regions["one"][0]


def test_box_above_the_top_is_copied_into_the_previous_page():
    regions = {"two": [_box(y=-30)]}
    copies = spilled_regions(PAGES, 0, regions)
    assert [(c["x"], c["y"]) for c in copies] == [(150, 370)]


def test_boxes_inside_their_page_hidden_or_empty_are_not_copied():
    regions = {"one": [_box(y=100), _box(visible=False), _box(applied_text=" ")]}
    assert spilled_regions(PAGES, 1, regions) == []


def test_the_page_being_edited_is_left_out_and_copies_are_never_copied_again():
    regions = {"one": [_box()]}
    assert spilled_regions(PAGES, 1, regions, skip="one") == []
    joined = with_spilled(PAGES, regions)
    assert len(joined["two"]) == 1 and len(with_spilled(PAGES, joined)["two"]) == 1
    assert regions == {"one": [_box()]}


def test_the_copy_keeps_the_typography_of_the_page_it_comes_from():
    regions = {"one": [_box(style={"font_size": 20})]}
    styles = {"one": {"typography": {"font_family": "Arial", "font_size": 40}}}
    copy = spilled_regions(PAGES, 1, regions, styles)[0]
    assert copy["style"] == {"font_family": "Arial", "font_size": 20}


def test_strip_draws_the_text_on_both_sides_of_the_join(tmp_path):
    pages = []
    for name in ("1.png", "2.png"):
        Image.new("RGB", (400, 400), "white").save(tmp_path / name)
        pages.append(Page(name, tmp_path / name, 400, 400))
    box = _box(x=50, y=340, width=300, height=120, applied_text="TEXTO QUE CRUZA", style={"font_size": 30})
    strip = ChapterStrip(pages, {page_key(pages[0]): [box]})
    upper = np.asarray(strip.render_page(0))
    lower = np.asarray(strip.render_page(1))
    assert (upper[340:] < 128).any() and (lower[:60] < 128).any()
    assert not (lower[60:] < 128).any()


def test_the_half_with_the_text_grows_over_the_other_half():
    from core.seam_balloons import join_boxes
    upper = {"x": 100, "y": 340, "width": 200, "height": 60}
    lower = {"x": 60, "y": 0, "width": 180, "height": 40}
    join_boxes(upper, dict(lower), (400, 400), (300, 500), True)
    # The lower page is 100 px narrower and centred: its box is 50 px further right.
    assert upper == {"x": 100, "y": 340, "width": 200, "height": 100}
    lower_anchor = dict(lower)
    join_boxes(lower_anchor, {"x": 100, "y": 340, "width": 200, "height": 60}, (300, 500), (400, 400), False)
    assert lower_anchor == {"x": 50, "y": -60, "width": 200, "height": 100}
