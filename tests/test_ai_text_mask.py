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


def test_prepare_masks_textured_background_uses_ai_mask_for_lama(tmp_path, monkeypatch):
    path, rgb, letters, glow, region = gradient_page(tmp_path)
    probability = np.where(letters > 0, 0.95, 0.0).astype(np.float32)
    origin = context_origin(region, rgb.shape)
    segmenter = FakeSegmenter(probability, origin)
    manager = make_manager(tmp_path, monkeypatch, segmenter)
    plan = manager.prepare_masks(path, [region], lambda _: None, lambda: False)
    assert segmenter.calls == 1
    assert len(plan["entries"]) == 1
    entry = plan["entries"][0]
    assert entry["method"] == "lama"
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
    assert manager.ai_text_mask is False
    assert "ONNX load failed" in manager.ai_text_mask_error
