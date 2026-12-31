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


def test_page_with_context_and_back(tmp_path):
    from core.seam_balloons import crosses_join, page_with_context, without_context
    for name, colour, size in (("1.png", "red", (200, 400)), ("2.png", "white", (200, 500)),
                               ("3.png", "blue", (180, 400))):
        Image.new("RGB", size, colour).save(tmp_path / name)
    joined, top = page_with_context(tmp_path / "2.png", tmp_path / "1.png", tmp_path / "3.png",
                                    context=300, directory=tmp_path / "seams")
    with Image.open(joined) as image:
        # 300 px of the page above; the one below has another width and is left out.
        assert top == 300 and image.size == (200, 800)
        assert image.getpixel((5, 299)) == (255, 0, 0) and image.getpixel((5, 300)) == (255, 255, 255)
    mask = np.zeros((100, 20), np.uint8)
    mask[:, :] = 255
    pixels = np.arange(100, dtype=np.uint8)[:, None, None].repeat(20, 1).repeat(3, 2)
    result = {"patches": [{"x": 4, "y": 250, "pixels": pixels, "mask": mask},      # 50 rows above the page
                          {"x": 4, "y": 100, "pixels": pixels, "mask": mask}],     # all of it in the band above
              "targets": [{"id": "a", "y": 310}]}
    back = without_context(result, top, 500)
    assert [(p["y"], p["mask"].shape, int(p["pixels"][0, 0, 0])) for p in back["patches"]] == [(0, (50, 20), 50)]
    assert back["targets"] == [{"id": "a", "y": 10}]
    assert crosses_join({"x": 0, "y": 450, "width": 10, "height": 80}, 500)
    assert crosses_join({"x": 0, "y": 10, "width": 10, "height": 80, "seam_partner": "b"}, 500)
    assert not crosses_join({"x": 0, "y": 10, "width": 10, "height": 80}, 500)
