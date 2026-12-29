"""Long chapters stay responsive, and the window answers without repeating itself."""
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtGui import QIcon, QImage

from core.channel_ops import channels_max, channels_min, channels_norm
from core.history_manager import HistoryManager
from core.project_io import load_project_bundle, page_key, save_project_bundle
from core.project_manager import Page
from test_direct_repairs import wait_for
from test_open_chapter import empty_window  # noqa: F401 - fixture
from ui.images_panel import ImageListItem
from ui.main_window import _classify_boxes
from ui.motion import gliding
from ui.widgets.icons import icon


def snapshot(**texts):
    return {
        "page_regions": {key: [{"x": 1, "text": value}] for key, value in texts.items()},
        "page_texts": dict(texts), "page_styles": {key: {} for key in texts}, "active_index": 0,
    }


def test_history_shares_untouched_pages_but_never_hands_them_out():
    history = HistoryManager()
    history.reset(snapshot(a="uno", b="dos"))
    assert history.record(snapshot(a="uno", b="tres"))
    assert not history.record(snapshot(a="uno", b="tres"))
    first, second = history._entries
    assert first["page_regions"]["a"] is second["page_regions"]["a"]
    assert first["page_regions"]["b"] is not second["page_regions"]["b"]
    undone = history.undo()
    assert undone["page_texts"]["b"] == "dos"
    undone["page_regions"]["a"][0]["text"] = "cambiado"
    assert history.redo()["page_regions"]["a"][0]["text"] == "uno"


def test_history_keeps_its_copy_when_the_document_changes_in_place():
    history, live = HistoryManager(), snapshot(a="uno")
    history.reset(live)
    live["page_regions"]["a"][0]["text"] = "dos"
    assert history.record(live)
    assert history.undo()["page_regions"]["a"][0]["text"] == "uno"


def test_history_notices_added_and_removed_pages():
    history = HistoryManager()
    history.reset(snapshot(a="uno", b="dos"))
    assert history.record(snapshot(a="uno"))
    assert set(history.undo()["page_regions"]) == {"a", "b"}


def test_a_saved_project_gives_back_the_same_pixels(tmp_path):
    source = tmp_path / "1.png"
    Image.new("RGB", (80, 60), "white").save(source)
    page = Page(name="1.png", path=source, width=80, height=60)
    noise = np.random.default_rng(3)
    patches = [{
        "id": f"p{n}", "x": n, "y": 2,
        "pixels": noise.integers(0, 256, (20, 30, 3), np.uint8),
        "mask": noise.integers(0, 256, (20, 30), np.uint8),
        "residual_mask": np.full((20, 30), 255 * (n % 2), np.uint8),
    } for n in range(9)]
    key = page_key(page)
    save_project_bundle(tmp_path / "a.mseproj", [page], 0, {key: []}, {key: {"patches": patches}},
                        {key: ""}, {key: {}}, {}, "", "", {}, {})
    loaded = next(iter(load_project_bundle(tmp_path / "a.mseproj")["clean_results"].values()))["patches"]
    assert [patch["id"] for patch in loaded] == [patch["id"] for patch in patches]
    for before, after in zip(patches, loaded):
        assert np.array_equal(before["pixels"], after["pixels"])
        assert np.array_equal(before["mask"], after["mask"])


@pytest.mark.parametrize("kind", (np.uint8, np.int16, np.float32))
def test_colour_reductions_match_numpy(kind):
    values = np.random.default_rng(1).integers(0, 200, (40, 50, 3)).astype(kind)
    assert np.array_equal(channels_max(values), values.max(axis=2))
    assert np.array_equal(channels_min(values), values.min(axis=2))
    as_float = values.astype(np.float32)
    assert np.allclose(channels_norm(as_float), np.linalg.norm(as_float, axis=2), rtol=1e-6)


@pytest.fixture
def long_chapter(tmp_path):
    folder = tmp_path / "largo"
    folder.mkdir()
    for number in range(1, 41):
        Image.new("RGB", (60, 90), "white").save(folder / f"{number:03}.png")
    return folder


def test_every_page_of_a_long_chapter_gets_its_card(empty_window, long_chapter):  # noqa: F811
    window = empty_window
    window.load_chapter_folder(Path(long_chapter))
    listing = window.images_panel.list
    wait_for(lambda: listing.count() == 40
             and all(isinstance(listing.itemWidget(listing.item(n)), ImageListItem) for n in range(40)))
    names = [listing.itemWidget(listing.item(n)).name.text() for n in range(40)]
    assert names == [f"{n:03}.png" for n in range(1, 41)]


def test_what_went_well_leaves_by_itself_and_an_error_stays(empty_window):  # noqa: F811
    bar = empty_window.task_progress
    bar.start("Limpiar", owner="a")
    bar.finish(owner="a")
    assert bar._leave.isActive()
    bar._leave.timeout.emit()
    assert bar.isHidden()
    bar.start("Limpiar", owner="b")
    bar.finish("Falló", owner="b")
    assert not bar._leave.isActive() and not bar.isHidden()


def test_nothing_that_cannot_start_looks_available(empty_window, long_chapter):  # noqa: F811
    window = empty_window
    window.load_chapter_folder(Path(long_chapter))
    wait_for(lambda: window._displayed_page_path is not None and window.task_progress._owner is None)
    buttons = [*window.ai_panel._primary_buttons.values(), window.ai_panel.detect_button,
               window.ai_panel.process_chapter_button, window.layers.empty_action]
    window.task_progress.start("Traducir", owner="a")
    assert not any(button.isEnabled() for button in buttons)
    window.layers.set_image_layers(True, False, {})
    assert not window.layers.empty_action.isEnabled()
    window.task_progress.finish(owner="a")
    assert all(button.isEnabled() for button in buttons)


def test_a_disabled_icon_is_darker(empty_window):  # noqa: F811
    def light(mode):
        image = icon("undo").pixmap(16, 16, mode).toImage()
        return max(image.pixelColor(x, y).lightness() * (image.pixelColor(x, y).alpha() > 200)
                   for x in range(image.width()) for y in range(image.height()))
    assert light(QIcon.Disabled) < light(QIcon.Normal)


def test_another_chapter_does_not_inherit_marks(empty_window, long_chapter, tmp_path):  # noqa: F811
    panel = empty_window.images_panel
    pages = [Page(name=f"{n}.png", path=tmp_path / f"{n}.png") for n in range(2)]
    panel.refresh_pages(pages)
    panel.set_statuses([{"clean": True}, {"error": "Falló"}])
    panel.refresh_pages(pages)
    assert len(panel._statuses) == 2
    panel.refresh_pages([Page(name="x.png", path=tmp_path / "otro" / "x.png")])
    assert panel._statuses == []


def test_any_other_scroll_takes_over_the_glide(empty_window, long_chapter, monkeypatch):  # noqa: F811
    window = empty_window
    window.load_chapter_folder(Path(long_chapter))
    listing = window.images_panel.list
    bar = listing.verticalScrollBar()
    wait_for(lambda: listing.count() == 40 and bar.maximum() > 500 and window.task_progress._owner is None)
    monkeypatch.setenv("KUROPANEL_MOTION", "1")
    with gliding(bar):
        bar.setValue(400)
    assert "glide" in bar.__dict__["_motions"]
    bar.setValue(bar.maximum())
    assert "glide" not in bar.__dict__["_motions"]
    assert bar.value() == bar.maximum()


def test_a_page_opens_although_its_balloons_cannot_be_classified(monkeypatch):
    image = QImage(40, 40, QImage.Format_RGB888)
    image.fill(0)
    boxes = [(1, 1, 9, 9), (5, 5, 9, 9)]
    assert _classify_boxes(image, boxes, lambda: True) == {}
    assert set(_classify_boxes(image, boxes, lambda: False)) == set(boxes)
    monkeypatch.setattr("ui.main_window.classify_balloon", lambda *_: 1 / 0)
    assert _classify_boxes(image, boxes, lambda: False) == {}


def test_the_text_network_warms_up_at_the_size_of_a_balloon(tmp_path, monkeypatch):
    from core.ai_text_mask import ComicTextSegmenter
    from core.cleaning_manager import CleaningManager

    manager, sizes = CleaningManager(tmp_path), []
    segmenter = ComicTextSegmenter.__new__(ComicTextSegmenter)
    segmenter._scale, segmenter._fixed = .5, False
    segmenter._run = lambda canvas: sizes.append(canvas.shape[:2]) or np.zeros(canvas.shape[:2], np.float32)
    for name in ("_get_ocr_session", "_get_lama_session", "_get_migan_session", "_text_mask", "_inpaint"):
        monkeypatch.setattr(manager, name, lambda *_: None)
    monkeypatch.setattr(manager, "ai_text_mask_active", lambda: True)
    monkeypatch.setattr(manager, "_get_text_segmenter", lambda: segmenter)
    manager.warm_up()
    assert sizes == [(192, 192)]
