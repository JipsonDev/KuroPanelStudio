"""Pixel-level AI text masks: segmenter tiling, letter selection and guards.

Everything runs on synthetic artwork with fake ONNX sessions; no real model
is loaded.
"""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from PIL import Image

from core import ai_text_mask
from core.ai_text_mask import (
    INPUT_SIZE,
    fit_balloon_gradient,
    render_balloon_gradient,
    SEGMENT_MARGIN,
    SELECTION_REACH,
    ComicTextSegmenter,
    balloon_interior,
    build_ai_text_mask,
    guard_flat_balloon,
)
from core.cleaning_manager import CleaningManager


# --------------------------------------------------------------------------
# Fake ONNX session
# --------------------------------------------------------------------------
class FakeSession:
    """Echo the red channel of the input as the ``seg`` output."""

    def __init__(self, shape=(1, 3, "height", "width"), outputs=("seg",)):
        self.shape = shape
        self.outputs = outputs
        self.calls: list[tuple[int, ...]] = []

    def get_inputs(self):
        return [SimpleNamespace(name="images", shape=list(self.shape))]

    def get_outputs(self):
        return [SimpleNamespace(name=name) for name in self.outputs]

    def run(self, names, feed):
        assert names is None
        tensor = feed["images"]
        assert tensor.dtype == np.float32 and tensor.ndim == 4
        self.calls.append(tuple(tensor.shape))
        seg = tensor[:, :1].copy()
        return [
            seg if name == "seg" else np.full_like(seg, 0.77)
            for name in self.outputs
        ]


def random_rgb(height, width, seed=0):
    return np.random.default_rng(seed).integers(0, 256, (height, width, 3), dtype=np.uint8)


def test_dynamic_input_is_padded_to_multiple_of_64_and_cropped_back():
    session = FakeSession()
    rgb = random_rgb(100, 150)
    result = ComicTextSegmenter(session, scale=1.0).probability(rgb)
    assert session.calls == [(1, 3, 128, 192)]
    assert result.shape == (100, 150) and result.dtype == np.float32
    np.testing.assert_allclose(result, rgb[..., 0] / 255.0, atol=1e-6)


def test_default_scale_segments_at_half_resolution_and_restores_size():
    session = FakeSession()
    rgb = np.full((200, 300, 3), 128, np.uint8)
    result = ComicTextSegmenter(session).probability(rgb)
    # 100x150 at half scale, padded to 128x192.
    assert session.calls == [(1, 3, 128, 192)]
    assert result.shape == (200, 300)
    np.testing.assert_allclose(result, 128 / 255.0, atol=1e-6)


def test_large_crop_is_tiled_and_every_pixel_is_covered():
    session = FakeSession()
    height, width = 1100, 2300
    rgb = random_rgb(height, width, seed=1)
    rgb[..., 0] = np.maximum(rgb[..., 0], 1)  # no pixel may legitimately be 0
    result = ComicTextSegmenter(session, scale=1.0).probability(rgb)
    assert len(session.calls) > 1
    for _, _, h, w in session.calls:
        assert h <= INPUT_SIZE and w <= INPUT_SIZE
        assert h % 64 == 0 and w % 64 == 0
    assert result.shape == (height, width)
    assert np.all(result > 0)
    np.testing.assert_allclose(result, rgb[..., 0] / 255.0, atol=1e-6)


def test_fixed_shape_session_receives_full_1024_canvas():
    session = FakeSession(shape=(1, 3, 1024, 1024))
    rgb = random_rgb(90, 70, seed=2)
    result = ComicTextSegmenter(session, scale=1.0).probability(rgb)
    assert session.calls == [(1, 3, 1024, 1024)]
    np.testing.assert_allclose(result, rgb[..., 0] / 255.0, atol=1e-6)


def test_fixed_shape_session_tiles_large_crop():
    session = FakeSession(shape=(1, 3, 1024, 1024))
    rgb = random_rgb(1030, 300, seed=3)
    result = ComicTextSegmenter(session, scale=1.0).probability(rgb)
    assert session.calls and all(call == (1, 3, 1024, 1024) for call in session.calls)
    np.testing.assert_allclose(result, rgb[..., 0] / 255.0, atol=1e-6)


def test_output_named_seg_is_selected_among_several():
    session = FakeSession(outputs=("blk", "seg", "det"))
    rgb = random_rgb(64, 64, seed=4)
    result = ComicTextSegmenter(session, scale=1.0).probability(rgb)
    np.testing.assert_allclose(result, rgb[..., 0] / 255.0, atol=1e-6)
    assert not np.allclose(result, 0.77)


def test_first_output_is_used_without_seg_name():
    session = FakeSession(outputs=("seg_out", "other"))
    # Neither is named "seg": index 0 is used; our fake fills non-"seg" names
    # with 0.77, so the first output is that constant.
    result = ComicTextSegmenter(session, scale=1.0).probability(random_rgb(32, 32))
    np.testing.assert_allclose(result, 0.77, atol=1e-6)


# --------------------------------------------------------------------------
# build_ai_text_mask
# --------------------------------------------------------------------------
def blank_scene(height=200, width=300, value=128):
    rgb = np.full((height, width, 3), value, np.uint8)
    probability = np.zeros((height, width), np.float32)
    selection = np.zeros((height, width), np.uint8)
    return rgb, probability, selection


def test_letters_touching_selection_are_kept_far_components_dropped():
    rgb, probability, selection = blank_scene()
    selection[80:120, 100:200] = 255
    inside = (slice(90, 110), slice(120, 130))
    crossing = (slice(90, 110), slice(195, 215))  # leaves the box on the right
    near = (slice(90, 110), slice(200 + SELECTION_REACH - 5, 200 + SELECTION_REACH + 5))
    far = (slice(90, 110), slice(270, 285))
    for area in (inside, crossing, near, far):
        probability[area] = 0.9
    mask, letters = build_ai_text_mask(rgb, probability, selection)
    assert letters.dtype == np.uint8 and set(np.unique(letters)) <= {0, 255}
    for area in (inside, crossing, near):
        assert np.all(letters[area] == 255)
        assert np.all(mask[area] == 255)
    assert not np.any(letters[far])
    assert not np.any(mask[far])


def test_below_threshold_probability_is_ignored():
    rgb, probability, selection = blank_scene()
    selection[80:120, 100:200] = 255
    probability[90:110, 120:140] = ai_text_mask.SEG_THRESHOLD * 0.9
    mask, letters = build_ai_text_mask(rgb, probability, selection)
    assert not np.any(mask) and not np.any(letters)


def test_small_enclosed_holes_are_filled():
    rgb, probability, selection = blank_scene()
    selection[60:140, 100:200] = 255
    probability[80:120, 130:170] = 0.9
    probability[90:110, 140:160] = 0.0  # 20x20 hole the network left out
    mask, letters = build_ai_text_mask(rgb, probability, selection, final_dilation=1)
    assert not np.any(letters[95:105, 145:155])
    assert np.all(mask[90:110, 140:160] == 255)


def test_large_hole_is_not_filled():
    rgb, probability, selection = blank_scene(300, 300)
    selection[20:280, 20:280] = 255
    probability[40:260, 40:260] = 0.9
    probability[50:250, 50:250] = 0.0  # 40000 px > MAX_FILLED_HOLE
    mask, _ = build_ai_text_mask(rgb, probability, selection, final_dilation=1)
    assert not np.any(mask[100:200, 100:200])


def test_coloured_outline_around_letter_is_grown_flat_background_is_not():
    rgb, probability, selection = blank_scene(value=128)
    selection[60:140, 100:200] = 255
    letter = np.zeros(selection.shape, np.uint8)
    cv2.rectangle(letter, (135, 85), (165, 115), 255, -1)
    glow = cv2.dilate(letter, np.ones((13, 13), np.uint8)) > 0  # 6 px ring
    rgb[glow] = (40, 120, 255)
    rgb[letter > 0] = (0, 0, 0)
    probability[letter > 0] = 0.95
    mask, letters = build_ai_text_mask(rgb, probability, selection, final_dilation=1)
    np.testing.assert_array_equal(letters > 0, letter > 0)
    assert np.all(mask[glow] == 255)
    background = ~cv2.dilate(glow.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    assert not np.any(mask[background])


def test_flat_background_around_letter_is_not_grown():
    rgb, probability, selection = blank_scene(value=200)
    selection[60:140, 100:200] = 255
    letter = np.zeros(selection.shape, np.uint8)
    cv2.rectangle(letter, (135, 85), (165, 115), 255, -1)
    rgb[letter > 0] = 0
    probability[letter > 0] = 0.95
    mask, _ = build_ai_text_mask(rgb, probability, selection, final_dilation=5)
    allowed = cv2.dilate(letter, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    assert np.all(mask[letter > 0] == 255)
    assert not np.any((mask > 0) & (allowed == 0))


def test_empty_probability_gives_empty_masks():
    rgb, probability, selection = blank_scene()
    selection[60:140, 100:200] = 255
    mask, letters = build_ai_text_mask(rgb, probability, selection)
    assert mask.shape == letters.shape == selection.shape
    assert mask.dtype == letters.dtype == np.uint8
    assert not np.any(mask) and not np.any(letters)


# --------------------------------------------------------------------------
# balloon_interior / guard_flat_balloon
# --------------------------------------------------------------------------
def outlined_balloon(textured=True, seed=5):
    height, width = 240, 360
    if textured:
        noise = np.random.default_rng(seed).integers(-12, 13, (height, width, 1))
        rgb = np.clip(130 + noise, 0, 255).astype(np.uint8).repeat(3, axis=2)
    else:
        rgb = np.full((height, width, 3), 150, np.uint8)
    interior = np.zeros((height, width), np.uint8)
    cv2.ellipse(interior, (180, 120), (140, 90), 0, 0, 360, 255, -1)
    rgb[interior > 0] = 255
    outline = np.zeros_like(interior)
    cv2.ellipse(outline, (180, 120), (140, 90), 0, 0, 360, 255, 4)
    rgb[outline > 0] = 0
    letters = np.zeros_like(interior)
    cv2.putText(letters, "HELLO", (95, 135), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 255, 4)
    rgb[letters > 0] = 0
    selection = np.zeros_like(interior)
    selection[90:150, 85:275] = 255
    return rgb, interior, outline, letters, selection


def test_balloon_interior_covers_letters_but_not_outline():
    rgb, interior, outline, letters, selection = outlined_balloon()
    region = balloon_interior(rgb, letters, selection, (255, 255, 255))
    assert region is not None and region.dtype == bool
    assert np.all(region[letters > 0])
    assert not np.any(region[outline > 0])
    assert not np.any(region[interior == 0])


def test_balloon_interior_none_without_fill_or_letters():
    rgb, _, _, letters, selection = outlined_balloon()
    assert balloon_interior(rgb, letters, selection, None) is None
    assert balloon_interior(rgb, np.zeros_like(letters), selection, (255, 255, 255)) is None


def test_guard_removes_outline_pixels_and_keeps_letters():
    rgb, _, outline, letters, selection = outlined_balloon()
    mask = cv2.dilate(letters, np.ones((5, 5), np.uint8))
    # A short stretch of the outline next to the text was grown into the mask.
    stray = np.zeros_like(outline)
    stray[115:135, 30:50] = 255
    stray &= outline
    assert np.any(stray)
    mask = cv2.bitwise_or(mask, stray)
    guarded = guard_flat_balloon(rgb, mask, letters, selection, (255, 255, 255))
    assert not np.any(guarded[outline > 0])
    assert np.all(guarded[letters > 0] == 255)
    assert np.count_nonzero(guarded) > 0.9 * np.count_nonzero(mask & ~stray)


def test_guard_keeps_letter_touching_outline_from_inside():
    rgb, _, outline, letters, selection = outlined_balloon()
    bar = np.zeros_like(letters)
    cv2.rectangle(bar, (180, 150), (186, 212), 255, -1)  # reaches the bottom outline
    assert np.any(cv2.dilate(bar, np.ones((3, 3), np.uint8)) & outline)
    rgb[bar > 0] = 0
    all_letters = cv2.bitwise_or(letters, bar)
    mask = cv2.dilate(all_letters, np.ones((5, 5), np.uint8))
    guarded = guard_flat_balloon(rgb, mask, all_letters, selection, (255, 255, 255))
    assert np.all(guarded[bar > 0] == 255)
    assert np.all(guarded[letters > 0] == 255)
    outline_only = (outline > 0) & (all_letters == 0)
    assert not np.any(guarded[outline_only])


def test_guard_drops_letters_found_on_white_lines_outside_the_balloon():
    # Real page: a web of white highlight lines beside a flat balloon. The
    # network marked strokes on the web as letters; filling them painted
    # white blotches over the art.
    rgb, interior, _, letters, selection = outlined_balloon()
    web = np.zeros_like(letters)
    for x in (6, 26):
        cv2.line(web, (x, 0), (x, 239), 255, 4)
    for y in (40, 80, 120, 160, 200):
        cv2.line(web, (0, y), (30, y), 255, 4)
    rgb[web > 0] = 255
    stray = np.zeros_like(letters)
    stray[30:210, 12:21] = 255
    rgb[stray > 0] = 0
    all_letters = cv2.bitwise_or(letters, stray)
    mask = cv2.dilate(all_letters, np.ones((5, 5), np.uint8))
    selection = np.zeros_like(letters)
    selection[20:220, 0:300] = 255
    removed_share = np.count_nonzero(mask[:, :36]) / np.count_nonzero(mask)
    assert removed_share > 0.35  # the old guard gave up and kept the strays
    guarded = guard_flat_balloon(rgb, mask, all_letters, selection, (255, 255, 255))
    assert not np.any(guarded[:, :36])
    assert np.all(guarded[letters > 0] == 255)


def test_guard_returns_mask_unchanged_when_too_much_would_be_removed():
    rgb, interior, _, letters, selection = outlined_balloon()
    mask = cv2.dilate(letters, np.ones((5, 5), np.uint8))
    # Most of the mask lies on the page outside the balloon.
    page = np.zeros_like(mask)
    page[:, :25] = 255
    page &= ~interior
    mask = cv2.bitwise_or(mask, page)
    guarded = guard_flat_balloon(rgb, mask, letters, selection, (255, 255, 255),
                                 max_removed_fraction=0.35)
    np.testing.assert_array_equal(guarded, mask)
    # With a permissive limit the same mask is cropped to the interior.
    cropped = guard_flat_balloon(rgb, mask, letters, selection, (255, 255, 255),
                                 max_removed_fraction=1.0)
    assert not np.any(cropped[interior == 0])


def test_guard_without_fill_colour_is_noop():
    rgb, _, outline, letters, selection = outlined_balloon()
    mask = cv2.bitwise_or(cv2.dilate(letters, np.ones((5, 5), np.uint8)), outline)
    guarded = guard_flat_balloon(rgb, mask, letters, selection, None)
    np.testing.assert_array_equal(guarded, mask)


def test_guard_empty_mask_is_noop():
    rgb, _, _, letters, selection = outlined_balloon()
    empty = np.zeros_like(letters)
    assert not np.any(guard_flat_balloon(rgb, empty, letters, selection, (255, 255, 255)))


# --------------------------------------------------------------------------
# Integration through CleaningManager.prepare_masks
# --------------------------------------------------------------------------
class FakeSegmenter:
    """Return a page-level probability sliced to the crop it is asked for."""

    def __init__(self, page_probability, origin):
        self.page_probability = page_probability
        self.origin = origin
        self.calls = 0

    def probability(self, rgb):
        self.calls += 1
        y, x = self.origin
        h, w = rgb.shape[:2]
        return self.page_probability[y:y + h, x:x + w].copy()


def context_origin(region, shape):
    """Top-left corner of the crop that prepare_masks sends to the segmenter."""
    margin = min(SEGMENT_MARGIN, CleaningManager.DETECTION_CONTEXT)
    return max(0, region["y"] - margin), max(0, region["x"] - margin)


def page_mask(plan, shape):
    full = np.zeros(shape, np.uint8)
    for entry in plan["entries"]:
        h, w = entry["mask"].shape
        x, y = entry["x"], entry["y"]
        full[y:y + h, x:x + w] |= entry["mask"]
    return full


def make_manager(tmp_path, monkeypatch, segmenter):
    (tmp_path / "comictextdetector_seg.onnx").write_bytes(b"fake model" * 200)
    manager = CleaningManager(tmp_path)
    assert manager.ai_text_mask_active()
    monkeypatch.setattr(manager, "_get_text_segmenter", lambda: segmenter)
    monkeypatch.setattr(manager, "_create_session",
                        lambda *_: pytest.fail("No ONNX session may be created"))
    monkeypatch.setattr(manager, "_lama", lambda *_: pytest.fail("No inpainting needed"))

    def fake_locator(rgb):
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        return np.where(gray < 60, 255, 0).astype(np.uint8)

    monkeypatch.setattr(manager, "_text_mask", fake_locator)
    return manager


def balloon_page(tmp_path):
    rgb, interior, outline, _, _ = outlined_balloon(seed=11)
    rgb = np.ascontiguousarray(rgb)
    rgb[(interior > 0) & (outline == 0)] = 255
    letters = np.zeros(interior.shape, np.uint8)
    # The first glyph sits a few pixels from the left outline, well within
    # the halo reach: unguarded growth would paint over the outline.
    cv2.putText(letters, "HOLA", (52, 138), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 255, 4)
    assert not np.any(letters & outline)
    rgb[letters > 0] = 0
    x, y, w, h = cv2.boundingRect(letters)
    region = dict(x=x - 4, y=y - 4, width=w + 8, height=h + 8)
    path = tmp_path / "balloon.png"
    Image.fromarray(rgb).save(path)
    return path, rgb, outline, letters, region


def test_prepare_masks_flat_balloon_keeps_outline(tmp_path, monkeypatch):
    path, rgb, outline, letters, region = balloon_page(tmp_path)
    probability = np.where(letters > 0, 0.95, 0.0).astype(np.float32)
    segmenter = FakeSegmenter(probability, context_origin(region, rgb.shape))
    manager = make_manager(tmp_path, monkeypatch, segmenter)
    plan = manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    assert segmenter.calls == 1
    assert len(plan["entries"]) == 1
    entry = plan["entries"][0]
    assert entry["method"] == "solid_fill"
    mask = page_mask(plan, rgb.shape[:2])
    assert not np.any(mask[outline > 0])
    assert np.all(mask[letters > 0] == 255)


@pytest.mark.parametrize("growth", [{}, {"flat": 6, "art": 6}])
def test_prepare_masks_tight_coloured_balloon_keeps_outline(tmp_path, monkeypatch, growth):
    """The whole balloon, outline included, used to be erased."""
    rgb = np.full((260, 420, 3), 255, np.uint8)
    outline = np.zeros(rgb.shape[:2], np.uint8)
    cv2.ellipse(rgb, (210, 130), (120, 48), 0, 0, 360, (250, 214, 120), cv2.FILLED)
    cv2.ellipse(outline, (210, 130), (120, 48), 0, 0, 360, 255, 3)
    rgb[outline > 0] = 12
    letters = np.zeros(rgb.shape[:2], np.uint8)
    cv2.putText(letters, "ESTO ES", (142, 124), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 255, 2)
    cv2.putText(letters, "IMPOSIBLE", (127, 156), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 255, 2)
    outline[cv2.dilate(letters, np.ones((5, 5), np.uint8)) > 0] = 0
    rgb[letters > 0] = (120, 20, 30)
    x, y, w, h = cv2.boundingRect(letters)
    region = dict(x=x - 4, y=y - 4, width=w + 8, height=h + 8, mask_growth=growth)
    path = tmp_path / "coloured.png"
    Image.fromarray(rgb).save(path)
    probability = np.where(letters > 0, 0.95, 0.0).astype(np.float32)
    segmenter = FakeSegmenter(probability, context_origin(region, rgb.shape))
    manager = make_manager(tmp_path, monkeypatch, segmenter)
    # Without a closed contour to rely on, as on a real, compressed page.
    monkeypatch.setattr("core.cleaning_manager.colour_connected_balloon_mask", lambda *_: None)
    plan = manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    mask = page_mask(plan, rgb.shape[:2])
    assert not np.any(mask[outline > 0])
    assert np.all(mask[letters > 0] == 255)


def gradient_page(tmp_path):
    height, width = 220, 340
    ramp = np.linspace(30, 220, width, dtype=np.float32)
    rgb = np.empty((height, width, 3), np.uint8)
    rgb[..., 0] = ramp.astype(np.uint8)
    rgb[..., 1] = (ramp[::-1] * 0.6 + 40).astype(np.uint8)
    rgb[..., 2] = 120
    rgb += np.random.default_rng(7).integers(0, 4, rgb.shape, dtype=np.uint8)
    letters = np.zeros((height, width), np.uint8)
    cv2.putText(letters, "BOOM", (80, 130), cv2.FONT_HERSHEY_SIMPLEX, 1.6, 255, 5)
    glow = cv2.dilate(letters, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))) > 0
    rgb[glow] = (255, 255, 80)
    rgb[letters > 0] = 0
    x, y, w, h = cv2.boundingRect(letters)
    region = dict(x=x - 3, y=y - 3, width=w + 6, height=h + 6)
    path = tmp_path / "gradient.png"
    Image.fromarray(rgb).save(path)
    return path, rgb, letters, glow, region


def test_prepare_masks_gradient_background_uses_ai_mask_and_gradient_fill(tmp_path, monkeypatch):
    path, rgb, letters, glow, region = gradient_page(tmp_path)
    probability = np.where(letters > 0, 0.95, 0.0).astype(np.float32)
    origin = context_origin(region, rgb.shape)
    segmenter = FakeSegmenter(probability, origin)
    manager = make_manager(tmp_path, monkeypatch, segmenter)
    plan = manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    assert segmenter.calls == 1
    assert len(plan["entries"]) == 1
    entry = plan["entries"][0]
    # A smooth ramp is reproduced exactly instead of being inpainted.
    assert entry["method"] == "gradient_fill"
    mask = page_mask(plan, rgb.shape[:2])
    assert np.all(mask[letters > 0] == 255)
    assert np.all(mask[glow] == 255)

    # The entry is exactly the AI mask built on the same context crop.
    cy, cx = origin
    context = CleaningManager.DETECTION_CONTEXT
    cy2 = min(rgb.shape[0], region["y"] + region["height"] + context)
    cx2 = min(rgb.shape[1], region["x"] + region["width"] + context)
    selection = np.zeros((cy2 - cy, cx2 - cx), np.uint8)
    selection[region["y"] - cy:region["y"] - cy + region["height"],
              region["x"] - cx:region["x"] - cx + region["width"]] = 255
    expected, _ = build_ai_text_mask(rgb[cy:cy2, cx:cx2], probability[cy:cy2, cx:cx2], selection)
    expected_page = np.zeros(rgb.shape[:2], np.uint8)
    expected_page[cy:cy2, cx:cx2] = expected
    np.testing.assert_array_equal(mask, expected_page)


def test_prepare_masks_without_ai_never_calls_segmenter(tmp_path, monkeypatch):
    path, rgb, letters, _, region = gradient_page(tmp_path)
    manager = make_manager(tmp_path, monkeypatch, None)
    monkeypatch.setattr(manager, "_get_text_segmenter",
                        lambda: pytest.fail("Segmenter must not run when disabled"))
    manager.set_ai_text_mask(False)
    assert not manager.ai_text_mask_active()
    plan = manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    assert plan["targets"]


def test_ai_inactive_without_model_file(tmp_path):
    manager = CleaningManager(tmp_path)
    assert manager.ai_text_mask
    assert not manager.ai_text_mask_active()


def test_mask_cache_key_changes_with_ai_toggle(tmp_path, monkeypatch):
    path, rgb, letters, _, region = gradient_page(tmp_path)
    probability = np.where(letters > 0, 0.95, 0.0).astype(np.float32)
    segmenter = FakeSegmenter(probability, context_origin(region, rgb.shape))
    manager = make_manager(tmp_path, monkeypatch, segmenter)
    enabled = manager._mask_source_key(path)
    manager.set_ai_text_mask(False)
    disabled = manager._mask_source_key(path)
    assert enabled != disabled
    assert enabled[:-1] == disabled[:-1]
    manager.set_ai_text_mask(True)
    assert manager._mask_source_key(path) == enabled
    # A plan prepared with AI is not served from cache once it is disabled.
    manager.set_ai_text_mask(True)
    manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    assert segmenter.calls == 1
    again = manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    assert again["cached"] and segmenter.calls == 1
    manager.set_ai_text_mask(False)
    fresh = manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    assert not fresh["cached"]
    assert segmenter.calls == 1


# --------------------------------------------------------------------------
# Review fixes: neighbours, outlines, load failures
# --------------------------------------------------------------------------


def test_neighbouring_text_within_reach_is_not_taken():
    selection = np.zeros((200, 300), np.uint8)
    selection[40:80, 40:140] = 255
    probability = np.zeros((200, 300), np.float32)
    probability[50:70, 50:130] = 0.9          # the box's own line
    probability[100:120, 50:130] = 0.9        # another balloon, 20 px below
    rgb = np.full((200, 300, 3), 255, np.uint8)
    _, letters = build_ai_text_mask(rgb, probability, selection)
    assert np.all(letters[50:70, 50:130] == 255)
    assert not np.any(letters[100:120, 50:130])


def test_glyph_cut_off_by_the_box_on_the_same_line_is_kept():
    selection = np.zeros((120, 300), np.uint8)
    selection[40:80, 40:150] = 255
    probability = np.zeros((120, 300), np.float32)
    probability[50:70, 50:140] = 0.9          # inside the box
    probability[50:70, 160:175] = 0.9         # last glyph, entirely outside
    rgb = np.full((120, 300, 3), 255, np.uint8)
    _, letters = build_ai_text_mask(rgb, probability, selection)
    assert np.all(letters[50:70, 160:175] == 255)


def test_guard_returns_the_given_fallback_when_balloon_is_not_found():
    rgb = np.full((100, 100, 3), 128, np.uint8)
    mask = np.zeros((100, 100), np.uint8)
    mask[40:60, 40:60] = 255
    fallback = np.zeros_like(mask)
    fallback[45:55, 45:55] = 255
    letters = fallback.copy()
    selection = np.zeros_like(mask)
    selection[35:65, 35:65] = 255
    result = guard_flat_balloon(rgb, mask, letters, selection, (255, 255, 255), fallback=fallback)
    np.testing.assert_array_equal(result, fallback)


def test_lfs_pointer_is_not_treated_as_a_model(tmp_path):
    (tmp_path / "comictextdetector_seg.onnx").write_text(
        "version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 65000000\n"
    )
    assert not CleaningManager(tmp_path).ai_text_mask_active()


def test_segmenter_load_failure_falls_back_to_heuristic_masks(tmp_path, monkeypatch):
    path, rgb, outline, letters, region = balloon_page(tmp_path)
    manager = make_manager(tmp_path, monkeypatch, None)

    def broken():
        raise RuntimeError("ONNX load failed")

    monkeypatch.setattr(manager, "_get_text_segmenter", broken)
    plan = manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    assert plan["entries"]
    assert manager.ai_text_mask_active() is False
    assert "ONNX load failed" in manager.ai_text_mask_error
    # The worker re-applies the setting on every request; the failure stays.
    manager.set_ai_text_mask(True)
    assert manager.ai_text_mask_active() is False


# --------------------------------------------------------------------------
# Round 2: INT8 on CPU, outlined SFX cores, gradient balloons
# --------------------------------------------------------------------------


def test_int8_model_is_used_on_cpu_and_fp32_on_gpu(tmp_path, monkeypatch):
    (tmp_path / "comictextdetector_seg.onnx").write_bytes(b"x" * 4096)
    (tmp_path / "comictextdetector_seg_int8.onnx").write_bytes(b"x" * 4096)
    manager = CleaningManager(tmp_path)
    monkeypatch.setattr(manager, "_gpu_inference_available", lambda: False)
    assert manager._text_segmenter_path().name == "comictextdetector_seg_int8.onnx"
    monkeypatch.setattr(manager, "_gpu_inference_available", lambda: True)
    assert manager._text_segmenter_path().name == "comictextdetector_seg.onnx"


def test_fp32_model_is_used_when_no_int8_copy_exists(tmp_path, monkeypatch):
    (tmp_path / "comictextdetector_seg.onnx").write_bytes(b"x" * 4096)
    manager = CleaningManager(tmp_path)
    monkeypatch.setattr(manager, "_gpu_inference_available", lambda: False)
    assert manager._text_segmenter_path().name == "comictextdetector_seg.onnx"


def test_outlined_sfx_core_missed_by_the_network_is_filled():
    rgb = np.zeros((240, 240, 3), np.uint8)
    rgb[...] = (90, 40, 150)                                  # purple art
    cv2.rectangle(rgb, (60, 60), (180, 180), (255, 255, 255), -1)   # white contour
    cv2.rectangle(rgb, (68, 68), (172, 172), (10, 10, 10), -1)      # black core
    probability = np.zeros((240, 240), np.float32)
    probability[68:90, 68:172] = 0.9                          # network sees only the top
    selection = np.zeros((240, 240), np.uint8)
    selection[55:185, 55:185] = 255
    mask, _ = build_ai_text_mask(rgb, probability, selection, final_dilation=1)
    assert np.all(mask[68:173, 68:173] == 255)
    assert np.count_nonzero(mask[60:181, 60:181]) >= 0.98 * 121 * 121
    assert not np.any(mask[:40]) and not np.any(mask[:, :40])


def test_outlined_fill_is_skipped_when_disabled():
    rgb = np.zeros((240, 240, 3), np.uint8)
    rgb[...] = (90, 40, 150)
    cv2.rectangle(rgb, (60, 60), (180, 180), (255, 255, 255), -1)
    cv2.rectangle(rgb, (68, 68), (172, 172), (10, 10, 10), -1)
    probability = np.zeros((240, 240), np.float32)
    probability[68:90, 68:172] = 0.9
    selection = np.zeros((240, 240), np.uint8)
    selection[55:185, 55:185] = 255
    mask, _ = build_ai_text_mask(rgb, probability, selection, final_dilation=1, outlined_glyphs=False)
    assert not np.any(mask[140:170, 90:150])


def test_gradient_is_fitted_and_reproduced():
    height, width = 160, 260
    ys, xs = np.mgrid[0:height, 0:width]
    rgb = np.stack([60 + xs * 0.6, 200 - ys * 0.5, 120 + 0.002 * (xs - 130) ** 2], -1)
    rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    original = rgb.copy()
    mask = np.zeros((height, width), np.uint8)
    cv2.putText(mask, "WAVE", (40, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 255, 5)
    rgb[mask > 0] = 0
    gradient = fit_balloon_gradient(rgb, mask)
    assert gradient is not None
    rendered = render_balloon_gradient(gradient, height, width)
    error = np.abs(rendered.astype(int) - original.astype(int))[mask > 0]
    assert error.max() <= 3


def test_gradient_is_rejected_on_art():
    rng = np.random.default_rng(3)
    rgb = rng.integers(0, 256, (160, 260, 3), dtype=np.uint8)
    rgb = cv2.GaussianBlur(rgb, (5, 5), 0)
    mask = np.zeros((160, 260), np.uint8)
    cv2.putText(mask, "WAVE", (40, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 255, 5)
    assert fit_balloon_gradient(rgb, mask) is None


def test_gradient_is_rejected_when_text_touches_the_crop_edge():
    rgb = np.full((100, 100, 3), 128, np.uint8)
    mask = np.zeros((100, 100), np.uint8)
    mask[0:30, 20:80] = 255
    assert fit_balloon_gradient(rgb, mask) is None


def test_clean_prepared_paints_the_fitted_gradient(tmp_path, monkeypatch):
    path, rgb, letters, glow, region = gradient_page(tmp_path)
    probability = np.where(letters > 0, 0.95, 0.0).astype(np.float32)
    segmenter = FakeSegmenter(probability, context_origin(region, rgb.shape))
    manager = make_manager(tmp_path, monkeypatch, segmenter)
    plan = manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    result = manager.clean_prepared(path, plan, lambda _: None, lambda: False)
    patch = result["patches"][0]
    x, y = patch["x"], patch["y"]
    h, w = patch["mask"].shape
    cleaned = rgb.copy()
    area = cleaned[y:y + h, x:x + w]
    area[patch["mask"] > 0] = patch["pixels"][patch["mask"] > 0]
    # Inside the former glow the ramp continues: red follows the column ramp.
    columns = np.nonzero(glow.any(axis=0))[0]
    expected_red = np.linspace(30, 220, rgb.shape[1])[columns]
    row = int(np.nonzero(glow.any(axis=1))[0].mean())
    got = cleaned[row, columns, 0].astype(float)
    assert np.abs(got - expected_red).max() <= 8
    assert patch["residual_pixels"] == 0


def test_white_balloon_paper_is_not_taken_for_a_glyph_contour():
    # White page, white balloon, letters touching the outline from inside.
    rgb = np.full((240, 300, 3), 255, np.uint8)
    cv2.ellipse(rgb, (150, 120), (120, 90), 0, 0, 360, (0, 0, 0), 3)    # outline
    letters = np.zeros((240, 300), np.uint8)
    cv2.putText(letters, "HEY", (95, 135), cv2.FONT_HERSHEY_SIMPLEX, 1.3, 255, 4)
    cv2.rectangle(letters, (28, 110), (60, 130), 255, -1)    # glyph touching the outline
    rgb[letters > 0] = 0
    probability = np.where(letters > 0, 0.9, 0.0).astype(np.float32)
    selection = np.zeros((240, 300), np.uint8)
    selection[90:150, 25:215] = 255
    mask, _ = build_ai_text_mask(rgb, probability, selection, final_dilation=1)
    outline = np.zeros((240, 300), np.uint8)
    cv2.ellipse(outline, (150, 120), (120, 90), 0, 0, 360, 255, 3)
    far_from_letters = cv2.dilate(letters, np.ones((31, 31), np.uint8)) == 0
    assert not np.any(mask[(outline > 0) & far_from_letters])


def test_flat_colour_is_not_a_gradient():
    rgb = np.full((160, 260, 3), 200, np.uint8)
    mask = np.zeros((160, 260), np.uint8)
    cv2.putText(mask, "FLAT", (40, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 255, 5)
    assert fit_balloon_gradient(rgb, mask) is None


# --------------------------------------------------------------------------
# Spiky and thought balloons: the network sees the zigzag outline as text
# --------------------------------------------------------------------------
def _text_lines_core(width=420, height=300):
    core = np.zeros((height, width), np.uint8)
    for row in range(3):
        y = 100 + row * 36
        for col in range(10):
            x = 80 + col * 26
            core[y:y + 24, x:x + 16] = 1
    return core


def _zigzag(core, y_base, amplitude=50, step=24, thickness=3):
    points = np.array([
        (x, y_base + (amplitude if i % 2 else 0)) for i, x in enumerate(range(10, core.shape[1] - 10, step))
    ], np.int32)
    cv2.polylines(core, [points], False, 1, thickness)


def test_zigzag_outline_far_from_text_is_dropped():
    core = _text_lines_core()
    _zigzag(core, 10)
    kept = ai_text_mask._drop_drawn_lines(core)
    text = _text_lines_core() > 0
    assert np.all(kept[text])
    assert np.count_nonzero(kept[:70]) == 0


def test_outline_fragments_below_the_text_do_not_form_a_line():
    core = _text_lines_core()
    # Two compact, glyph-sized blobs from broken spikes, far apart on one row.
    cv2.polylines(core, [np.array([(20, 250), (35, 266), (50, 250)], np.int32)], False, 1, 8)
    cv2.polylines(core, [np.array([(330, 250), (342, 266), (354, 250)], np.int32)], False, 1, 8)
    kept = ai_text_mask._drop_drawn_lines(core)
    assert np.all(kept[_text_lines_core() > 0])
    assert np.count_nonzero(kept[240:]) == 0


def test_short_text_line_of_two_glyphs_is_kept():
    core = _text_lines_core()
    core[240:264, 180:196] = 1
    core[240:264, 206:222] = 1
    kept = ai_text_mask._drop_drawn_lines(core)
    assert np.count_nonzero(kept[240:264]) == np.count_nonzero(core[240:264])


# --------------------------------------------------------------------------
# Outlined sound effects, giant lettering and dashes
# --------------------------------------------------------------------------
def test_letters_on_paper_are_recognised_and_outlined_sfx_on_art_is_not():
    letters = np.zeros((200, 300), np.uint8)
    letters[80:120, 100:200] = 255
    balloon = np.full((200, 300, 3), 255, np.uint8)
    assert ai_text_mask.paper_around_letters(balloon, letters, (255, 255, 255)) > 0.95
    sfx = np.zeros((200, 300, 3), np.uint8)
    sfx[:, :, 2] = 160  # artwork
    cv2.rectangle(sfx, (92, 72), (208, 128), (255, 255, 255), -1)  # white outline
    assert ai_text_mask.paper_around_letters(sfx, letters, (255, 255, 255)) < 0.2


def test_coarse_scales_only_for_big_boxes():
    assert ai_text_mask.coarse_scales(200, 120) == ()
    assert ai_text_mask.coarse_scales(400, 350) == (0.25,)
    assert ai_text_mask.coarse_scales(700, 1500) == (0.25, 0.125)


def _dash_case(points):
    rgb = np.full((160, 400, 3), 255, np.uint8)
    letters = np.zeros((160, 400), np.uint8)
    for col in range(4):
        x = 40 + col * 40
        rgb[60:90, x:x + 30] = 0
        letters[60:90, x:x + 30] = 255
    cv2.polylines(rgb, [np.array(points, np.int32)], False, (0, 0, 0), 3)
    selection = np.zeros((160, 400), np.uint8)
    selection[50:100, 30:200] = 255
    return rgb, letters, selection


def test_trailing_dash_is_added_to_the_mask():
    rgb, letters, selection = _dash_case([(205, 75), (300, 75)])
    mask = ai_text_mask.complete_dashes(rgb, letters.copy(), letters, (255, 255, 255), selection)
    assert mask[75, 290] == 255


def test_diagonal_outline_stroke_is_not_taken_for_a_dash():
    rgb, letters, selection = _dash_case([(205, 75), (260, 130)])
    mask = ai_text_mask.complete_dashes(rgb, letters.copy(), letters, (255, 255, 255), selection)
    assert mask[120, 250] == 0


def test_ellipsis_dots_do_not_make_a_glyph_look_like_an_outline_stroke():
    rgb = np.full((120, 400, 3), 255, np.uint8)
    mask = np.zeros((120, 400), np.uint8)
    letters = np.zeros((120, 400), np.uint8)
    for col in range(3):
        letters[40:80, 20 + col * 50:60 + col * 50] = 255
    for dot in range(6):
        letters[70:76, 200 + dot * 12:206 + dot * 12] = 255
    # A sparse glyph the network missed, about one glyph in size.
    cv2.rectangle(rgb, (300, 40), (340, 80), (0, 0, 0), 3)
    cv2.line(rgb, (300, 60), (340, 60), (0, 0, 0), 3)
    mask[36:84, 296:344] = 255
    kept = ai_text_mask.protect_drawn_lines(rgb, mask, letters, (255, 255, 255))
    assert np.count_nonzero(kept) == np.count_nonzero(mask)


def test_giant_brush_glyph_is_not_dropped_as_a_drawn_line():
    core = _text_lines_core(width=900, height=700)
    # A sound-effect glyph many lines tall, sparse but with thick strokes.
    cv2.line(core, (600, 50), (640, 650), 1, 30)
    cv2.line(core, (520, 300), (800, 320), 1, 30)
    kept = ai_text_mask._drop_drawn_lines(core)
    assert kept[600, 636] and kept[310, 700]


def test_large_title_glyphs_beside_small_caption_are_kept():
    # Real chapter title: two lines of ~100 px glyphs over a caption of many
    # small letters. The caption must not set the glyph size, or the open
    # glyphs (fill ~0.5, like å·¥) were dropped as off-line strokes.
    core = np.zeros((420, 760), np.uint8)
    for row in (40, 180):
        for x in (40, 180, 320, 460):
            core[row:row + 14, x:x + 100] = 1            # top bar
            core[row + 86:row + 100, x:x + 100] = 1      # bottom bar
            core[row + 14:row + 86, x + 43:x + 57] = 1  # stem
    for x in range(40, 700, 22):
        core[330:344, x:x + 12] = 1
    kept = ai_text_mask._drop_drawn_lines(core)
    np.testing.assert_array_equal(kept[:300] > 0, core[:300] > 0)
