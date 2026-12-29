"""Pixel-level text segmentation with a manga/comic-trained neural network.

The heuristic mask pipeline starts from ``ocr.onnx``, a text *region*
detector: it marks rectangles around lines, not the strokes of each letter.
Everything after it (colour clustering, glyph completion, border guards)
tries to recover the letters from those rectangles. When that recovery
fails, outlines and glows are left behind ("no borra todo el texto") or the
growth reaches the balloon contour ("borra los bordes del globo").

``comictextdetector.onnx`` (https://github.com/dmMaze/comic-text-detector)
was trained on manga and comics to segment the letters themselves. Its
``seg`` output is a per-pixel text probability that leaves balloon outlines,
speed lines and frames out. This module:

* runs the network at native resolution, tiling large crops;
* keeps the letters that belong to the selected box;
* grows the mask over coloured outlines and glows around the letters
  (SFX with a white contour, blue glow on system windows);
* for flat balloons, limits the fill to the balloon interior so the outline
  is never painted over.

All functions take and return ``numpy`` arrays: RGB ``uint8`` HxWx3 images and
``uint8`` 0/255 HxW masks, matching ``CleaningManager``.
"""
from __future__ import annotations

import threading

import cv2
import numpy as np

from core.channel_ops import channels_norm

MODEL_FILENAME = "comictextdetector_seg.onnx"
# Static INT8 copy for CPUs (scripts/export_text_segmenter.py --calibration).
INT8_MODEL_FILENAME = "comictextdetector_seg_int8.onnx"
# Source export (full model, fixed 1024x1024 input, GPL-3.0). The shipped
# file is derived from it with ``scripts/export_text_segmenter.py``.
SOURCE_MODEL_URL = (
    "https://github.com/zyddnys/manga-image-translator/releases/download/"
    "beta-0.3/comictextdetector.pt.onnx"
)
SOURCE_MODEL_SHA256 = "1a86ace74961413cbd650002e7bb4dcec4980ffa21b2f19b86933372071d718f"

INPUT_SIZE = 1024
# Crops are segmented at half resolution. Webtoon lettering at native size is
# larger than in the 1024 px whole pages the network was trained on; at 0.5x
# large SFX are segmented more completely and inference is ~3.5x faster.
# Measured on two real chapters (14 balloons/SFX) on CPU.
SEGMENT_SCALE = 0.5
TILE_OVERLAP = 128
SEG_THRESHOLD = 0.3
# A letter crossing the YOLO box by this much still belongs to it. Boxes are
# often a few pixels short of the first/last glyph or of tall SFX strokes.
SELECTION_REACH = 31
MIN_COMPONENT = 6
# Strokes longer than this many glyph sizes and sparse in their box are
# drawn lines (balloon outlines), not lettering.
LINE_LENGTH_FACTOR = 2.2
LINE_MAX_FILL = 0.3
OFF_LINE_MAX_FILL = 0.6
# Maximum width (px) of an outline or glow that is grown around the letters.
HALO_REACH = 14
HALO_CONTRAST = 28.0
# Enclosed gaps inside a letter (the black core of an outlined SFX that the
# network leaves out) are filled when they are at most this large.
MAX_FILLED_HOLE = 15000
# Margin around the YOLO box that is segmented: letters within reach plus
# their halo. Segmenting the whole 80 px detection context costs ~2x more.
SEGMENT_MARGIN = SELECTION_REACH + HALO_REACH + 8


# (scale, minimum short side of the box in page pixels)
COARSE_SCALES = ((0.25, 300), (0.125, 600))


class ComicTextSegmenter:
    """Thin, thread-safe wrapper around an ONNX Runtime session.

    The shipped file is the segmentation branch of comic-text-detector with
    a dynamic input size (the detection heads were pruned; the seg output is
    bit-identical). Crops are padded only to a multiple of 64, which is much
    cheaper than the original fixed 1024x1024 canvas. A full, fixed-size
    export with a ``seg`` output is also accepted.
    """

    def __init__(self, session, scale: float = SEGMENT_SCALE) -> None:
        self._session = session
        self._scale = float(scale)
        model_input = session.get_inputs()[0]
        self._input_name = model_input.name
        dims = list(model_input.shape)[2:]
        self._fixed = all(isinstance(value, int) and value > 0 for value in dims)
        names = [output.name for output in session.get_outputs()]
        self._seg_index = names.index("seg") if "seg" in names else 0
        self._lock = threading.Lock()

    def _run(self, canvas: np.ndarray) -> np.ndarray:
        tensor = np.ascontiguousarray(
            np.transpose(canvas, (2, 0, 1))[None].astype(np.float32) / 255.0
        )
        with self._lock:
            outputs = self._session.run(None, {self._input_name: tensor})
        return np.asarray(outputs[self._seg_index], dtype=np.float32)[0, 0]

    def probability(self, rgb: np.ndarray, scale: float | None = None) -> np.ndarray:
        """Return a float32 HxW text probability for an RGB uint8 crop.

        The crop is resized by ``scale`` (default SEGMENT_SCALE), padded to a
        multiple of 64, tiled with overlap when larger than 1024 px, and the
        probability is resized back to the crop.
        """
        scale = self._scale if scale is None else float(scale)
        height, width = rgb.shape[:2]
        if scale != 1.0 and min(height, width) * scale >= 16:
            small = cv2.resize(
                rgb,
                (max(1, round(width * scale)), max(1, round(height * scale))),
                interpolation=cv2.INTER_AREA,
            )
            return cv2.resize(
                self._probability_native(small), (width, height), interpolation=cv2.INTER_LINEAR,
            )
        return self._probability_native(rgb)

    def _probability_native(self, rgb: np.ndarray) -> np.ndarray:
        height, width = rgb.shape[:2]
        result = np.zeros((height, width), np.float32)
        step = INPUT_SIZE - TILE_OVERLAP
        for y in _tile_starts(height, step):
            for x in _tile_starts(width, step):
                tile = rgb[y:y + INPUT_SIZE, x:x + INPUT_SIZE]
                th, tw = tile.shape[:2]
                if self._fixed:
                    ch = cw = INPUT_SIZE
                else:
                    ch, cw = -(-th // 64) * 64, -(-tw // 64) * 64
                canvas = np.zeros((ch, cw, 3), np.uint8)
                canvas[:th, :tw] = tile
                seg = self._run(canvas)[:th, :tw]
                np.maximum(result[y:y + th, x:x + tw], seg, out=result[y:y + th, x:x + tw])
        return result


def coarse_scales(width: int, height: int) -> tuple[float, ...]:
    """Extra, smaller scales for a box big enough to hold giant lettering.

    The network was trained on ordinary text sizes. A sound effect a few
    hundred pixels tall is only recognised once it is shrunk to that size.
    """
    side = min(width, height)
    return tuple(scale for scale, minimum in COARSE_SCALES if side >= minimum)


def _tile_starts(length: int, step: int) -> list[int]:
    if length <= INPUT_SIZE:
        return [0]
    starts = list(range(0, length - INPUT_SIZE, step))
    starts.append(length - INPUT_SIZE)
    return starts


def _stroke_width(labels: np.ndarray, label: int, stat) -> float:
    """Typical stroke width of one component: twice its median inner distance."""
    x, y, w, h = (int(value) for value in stat[:4])
    piece = (labels[y:y + h, x:x + w] == label).astype(np.uint8)
    distance = cv2.distanceTransform(np.pad(piece, 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
    ridge = distance[(piece > 0) & (distance >= cv2.dilate(distance, np.ones((3, 3), np.uint8)))]
    return float(2.0 * np.median(ridge)) if ridge.size else 0.0


def _with_line_neighbour(dense: np.ndarray, stats: np.ndarray, glyph_size: float) -> np.ndarray:
    """Keep the dense glyphs that sit next to another one on the same row.

    Lettering comes in lines of several glyphs; a lone compact blob (a chunk
    of an outline spike) does not define a text line on its own.
    """
    index = np.flatnonzero(dense)
    if index.size < 2:
        return dense
    x = stats[index, cv2.CC_STAT_LEFT].astype(np.int64)
    y = stats[index, cv2.CC_STAT_TOP].astype(np.int64)
    w = stats[index, cv2.CC_STAT_WIDTH].astype(np.int64)
    h = stats[index, cv2.CC_STAT_HEIGHT].astype(np.int64)
    overlap = np.minimum(y[:, None] + h[:, None], y[None, :] + h[None, :]) - np.maximum(y[:, None], y[None, :])
    gap = np.maximum(x[:, None], x[None, :]) - np.minimum(x[:, None] + w[:, None], x[None, :] + w[None, :])
    near = (overlap >= 0.5 * np.minimum(h[:, None], h[None, :])) & (gap <= 2 * glyph_size)
    np.fill_diagonal(near, False)
    result = dense.copy()
    result[index[~near.any(axis=1)]] = False
    return result


def _drop_drawn_lines(core: np.ndarray) -> np.ndarray:
    """Remove long thin strokes the network mistakes for lettering.

    Spiky and thought balloons have zigzag outlines that look like strokes of
    text to the network. A glyph is about as tall as its line; an outline
    piece runs much longer than that while covering little of its box.
    """
    count, labels, stats, _ = cv2.connectedComponentsWithStats(core.astype(np.uint8), 8)
    if count <= 2:
        return core
    areas = stats[1:, cv2.CC_STAT_AREA]
    heights = stats[1:, cv2.CC_STAT_HEIGHT]
    widths = stats[1:, cv2.CC_STAT_WIDTH]
    glyphs = (areas >= 20) & (heights >= 6)
    if np.count_nonzero(glyphs) < 3:
        return core
    # Upper quartile: the dots of an ellipsis must not shrink the glyph size.
    glyph_size = float(np.percentile(np.minimum(heights[glyphs], widths[glyphs] * 2), 75))
    extent = np.maximum(heights, widths)
    fill = areas / np.maximum(1, heights * widths)
    drawn = (extent > LINE_LENGTH_FACTOR * glyph_size) & (fill < LINE_MAX_FILL)
    # Giant brush lettering is long and sparse too, but its strokes are thick.
    thick = np.zeros_like(drawn)
    for index in np.flatnonzero((extent > LINE_LENGTH_FACTOR * glyph_size) & (fill < OFF_LINE_MAX_FILL)):
        thick[index] = _stroke_width(labels, index + 1, stats[index + 1]) > max(8.0, 0.35 * glyph_size)
    drawn &= ~thick
    # Sparse pieces outside every text line (outline spikes, tips of rays)
    # are not lettering either. Text lines are the rows of the dense glyphs.
    # Lines are defined by full-size glyphs; outline fragments are smaller.
    typical_area = float(np.median(areas[glyphs]))
    dense = (
        glyphs & ~drawn & (fill >= LINE_MAX_FILL) & (areas >= 0.6 * typical_area)
        & (heights <= 1.6 * glyph_size)
    )
    tops = stats[1:, cv2.CC_STAT_TOP]
    dense = _with_line_neighbour(dense, stats[1:], glyph_size)
    if np.count_nonzero(dense) >= 3:
        rows = np.zeros(core.shape[0] + 1, np.int32)
        for top, height in zip(tops[dense], heights[dense]):
            rows[top] += 1
            rows[top + height] -= 1
        in_line = np.cumsum(rows)[:-1] > 0
        line_rows = np.concatenate([[0], np.cumsum(in_line)])
        covered = line_rows[tops + heights] - line_rows[tops]
        # Round dots (an ellipsis on its own line) are kept.
        drawn |= ~dense & ~thick & (fill < OFF_LINE_MAX_FILL) & (covered < 0.5 * heights)
    if not np.any(drawn):
        return core
    keep = np.concatenate([[False], ~drawn])
    kept = keep[labels] & (core > 0)
    # A glyph touching the outline is part of that long component. Keep the
    # pixels that continue a kept text line (same rows, next to its glyphs).
    reach = max(3, int(round(glyph_size)))
    line_band = cv2.dilate(
        kept.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_RECT, (2 * reach + 1, 1)),
    ) > 0
    line_band = cv2.erode(line_band.astype(np.uint8), np.ones((3, 1), np.uint8)) > 0
    return kept | ((core > 0) & ~keep[labels] & line_band)


def _letters_in_selection(probability: np.ndarray, selection: np.ndarray) -> np.ndarray:
    """Keep the letters of the box, including strokes and glyphs it cut off.

    A component is kept when a fair part of it lies in the box, or when it
    continues a kept text line (same rows, short gap). Text of a neighbouring
    balloon that merely comes within reach is left alone.
    """
    core = (probability > SEG_THRESHOLD).astype(np.uint8)
    if not np.any(core):
        return np.zeros_like(core, dtype=bool)
    core = _drop_drawn_lines(core).astype(np.uint8)
    reach = cv2.dilate(
        (selection > 0).astype(np.uint8),
        cv2.getStructuringElement(cv2.MORPH_RECT, (SELECTION_REACH * 2 + 1,) * 2),
    ) > 0
    # Join the pieces of one glyph before deciding membership, so a stroke
    # that leaves the box is kept with the rest of its letter.
    joined = cv2.dilate(core, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(joined, 8)
    if count <= 1:
        return np.zeros_like(core, dtype=bool)
    # Measure the network's own pixels, not the joined (dilated) area.
    letter_area = np.bincount(labels[core > 0], minlength=count)
    near_box = cv2.dilate((selection > 0).astype(np.uint8), np.ones((17, 17), np.uint8)) > 0
    inside_area = np.bincount(labels[(core > 0) & near_box], minlength=count)
    touching = np.zeros(count, bool)
    touching[np.unique(labels[reach & (joined > 0)])] = True
    valid = touching & (letter_area >= MIN_COMPONENT)
    valid[0] = False
    keep_labels = valid & (inside_area >= 0.25 * np.maximum(letter_area, 1))
    # Glyphs of a kept line that the box cut off entirely. A piece running
    # off the segmented area (the tip of a spiky outline) is not a glyph.
    height, width = core.shape
    x0, y0 = stats[:, cv2.CC_STAT_LEFT], stats[:, cv2.CC_STAT_TOP]
    on_edge = (
        (x0 == 0) | (y0 == 0)
        | (x0 + stats[:, cv2.CC_STAT_WIDTH] >= width) | (y0 + stats[:, cv2.CC_STAT_HEIGHT] >= height)
    )
    valid &= ~on_edge | keep_labels
    changed = True
    while changed:
        changed = False
        for label in np.flatnonzero(valid & ~keep_labels):
            x, y, w, h, _ = stats[label]
            for kept in np.flatnonzero(keep_labels):
                kx, ky, kw, kh, _ = stats[kept]
                rows = min(y + h, ky + kh) - max(y, ky)
                gap = max(kx - (x + w), x - (kx + kw), 0)
                if rows >= 0.5 * min(h, kh) and gap <= SELECTION_REACH:
                    keep_labels[label] = True
                    changed = True
                    break
    return keep_labels[labels] & (core > 0)


def _fill_small_holes(mask: np.ndarray) -> np.ndarray:
    """Fill enclosed gaps of a letter, e.g. the dark core of outlined SFX."""
    closed = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    inverse = (closed == 0).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(inverse, 4)
    height, width = mask.shape
    filled = closed > 0
    for label in range(1, count):
        x, y, w, h, area = stats[label]
        if area > MAX_FILLED_HOLE:
            continue
        if x == 0 or y == 0 or x + w >= width or y + h >= height:
            continue
        filled |= labels == label
    return filled | mask


def _grow_halo(rgb: np.ndarray, core: np.ndarray) -> np.ndarray:
    """Grow over pixels that differ from the local background near letters.

    The background is sampled on a ring just outside the reach, so a
    coloured contour or glow hugging the letters is added, while flat
    paper, a gradient or the art behind them is not.
    """
    if not np.any(core):
        return core
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    distance = cv2.distanceTransform((~core).astype(np.uint8), cv2.DIST_L2, 5)
    ring = (distance > HALO_REACH) & (distance <= HALO_REACH + 6)
    if np.count_nonzero(ring) < 20:
        return core
    kernel = (41, 41)
    weight = cv2.blur(ring.astype(np.float32), kernel)
    background = np.stack(
        [cv2.blur(lab[..., channel] * ring, kernel) for channel in range(3)], axis=-1
    ) / np.maximum(weight[..., None], 1e-3)
    background[weight < 0.01] = np.median(lab[ring], axis=0)
    contrast = channels_norm(lab - background)
    candidate = (contrast > HALO_CONTRAST) & (distance <= HALO_REACH)
    grown = core.copy()
    kernel3 = np.ones((3, 3), np.uint8)
    for _ in range(HALO_REACH):
        expanded = (cv2.dilate(grown.astype(np.uint8), kernel3) > 0) & (candidate | grown)
        if np.array_equal(expanded, grown):
            break
        grown = expanded
    return grown


def _complete_outlined_glyphs(rgb: np.ndarray, letters: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Fill SFX drawn with a white contour whose inside the network missed.

    Large black or gradient cores of outlined onomatopoeia are often only
    partly segmented. The white contour that touches the letters encloses
    the whole glyph: areas it encloses that contain letter pixels are added,
    with the contour itself.
    """
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    white = ((hsv[..., 2] >= 215) & (hsv[..., 1] <= 50)).astype(np.uint8)
    near = cv2.dilate(mask.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    _, labels = cv2.connectedComponents(white, connectivity=8)
    touching = np.unique(labels[near & (white > 0)])
    touching = touching[touching > 0]
    if touching.size == 0:
        return mask
    outline = np.isin(labels, touching)
    closed = cv2.morphologyEx(outline.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0
    count, holes, stats, _ = cv2.connectedComponentsWithStats((~closed).astype(np.uint8), 4)
    height, width = mask.shape
    letter_pixels = np.bincount(holes[letters], minlength=count)
    added = np.zeros_like(mask)
    for label in range(1, count):
        x, y, w, h, area = stats[label]
        if x == 0 or y == 0 or x + w >= width or y + h >= height:
            continue
        if letter_pixels[label] < 0.02 * area:
            continue
        hole = holes == label
        # A thin enclosed line that is mostly not letters is a drawn line,
        # e.g. a balloon outline surrounded by white paper and white page:
        # never add it. Glyph cores are thick.
        if letter_pixels[label] < 0.5 * area:
            sub = hole[y:y + h, x:x + w].astype(np.uint8)
            thickness = cv2.distanceTransform(
                cv2.copyMakeBorder(sub, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0), cv2.DIST_L2, 3,
            ).max()
            if thickness < 4:
                continue
        added |= hole
    if not np.any(added):
        return mask
    # A contour that is not a glyph outline (paper, speed lines) would
    # enclose far more than the letters: keep the mask as it was then.
    if np.count_nonzero(added & ~mask) > 2 * np.count_nonzero(mask):
        return mask
    contour = outline & (cv2.dilate(added.astype(np.uint8), np.ones((15, 15), np.uint8)) > 0)
    return mask | added | contour


def build_ai_text_mask(
    rgb: np.ndarray,
    probability: np.ndarray,
    selection: np.ndarray,
    final_dilation: int = 5,
    outlined_glyphs: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(mask, letters)`` as uint8 0/255 arrays.

    ``letters`` holds the network's letters only; ``mask`` adds filled
    letter gaps, the outline/glow halo and a small anti-aliasing margin.
    """
    letters = _letters_in_selection(probability, selection)
    if not np.any(letters):
        empty = np.zeros(selection.shape, np.uint8)
        return empty, empty
    mask = _fill_small_holes(letters)
    mask = _grow_halo(rgb, mask)
    if outlined_glyphs:
        mask = _complete_outlined_glyphs(rgb, letters, mask)
    mask = mask.astype(np.uint8) * 255
    if final_dilation > 1:
        mask = cv2.dilate(
            mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (final_dilation, final_dilation))
        )
    return mask, letters.astype(np.uint8) * 255


def balloon_interior(
    rgb: np.ndarray, letters: np.ndarray, selection: np.ndarray, fill_color, tolerance: float = 40.0
) -> np.ndarray | None:
    """Return the interior of the flat balloon that holds the letters.

    The interior is the paper-coloured area connected to the letters plus
    everything it encloses (the letters themselves). The outline is never
    part of it, because it is darker than the paper and surrounds, rather
    than being surrounded by, the interior. Returns None when no plausible
    balloon is found.
    """
    if fill_color is None or not np.any(letters):
        return None
    colour = np.asarray(fill_color, np.float32).reshape(1, 1, 3)
    distance = channels_norm(rgb.astype(np.float32) - colour)
    paper = (distance <= tolerance).astype(np.uint8)
    letters_bool = letters > 0
    count, labels = cv2.connectedComponents(paper, connectivity=4)
    if count <= 1:
        return None
    near_letters = cv2.dilate(letters_bool.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    inside = selection > 0
    paper_area = np.bincount(labels.ravel(), minlength=count)
    in_box = np.bincount(labels[inside], minlength=count)
    candidates = np.unique(labels[near_letters & inside & (paper > 0)])
    # The page around a balloon can share its colour; it barely overlaps the
    # text box compared with its size, unlike the balloon's own interior.
    candidates = [
        label for label in candidates
        if label > 0 and in_box[label] >= 0.05 * paper_area[label]
    ]
    if not candidates:
        return None
    # Stray letters the network finds in the art (white speed lines, a web of
    # highlights) touch light areas outside the balloon. Those areas run past
    # the letters instead of surrounding them, so keep only the components
    # that enclose a fair share of the letters, as a balloon's paper does.
    if len(candidates) > 1:
        touching = np.bincount(labels[near_letters & inside & (paper > 0)], minlength=count)
        candidates = sorted(candidates, key=lambda label: -touching[label])[:6]
        enclosed = {
            label: int(np.count_nonzero(_fill_enclosed(labels == label) & letters_bool))
            for label in candidates
        }
        best = max(enclosed.values())
        if best > 0:
            candidates = [label for label in candidates if enclosed[label] >= 0.25 * best]
    paper_region = np.isin(labels, candidates)
    # Letters count only when they touch that paper; the rest lie outside.
    reach = cv2.dilate(paper_region.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    letter_count, letter_labels = cv2.connectedComponents(letters_bool.astype(np.uint8), connectivity=8)
    attached = np.unique(letter_labels[reach & letters_bool])
    attached = attached[attached > 0]
    region = paper_region | np.isin(letter_labels, attached)
    return _fill_enclosed(region)


def grow_mask(rgb: np.ndarray, mask: np.ndarray, selection: np.ndarray, pixels: int,
              fill_color=None) -> np.ndarray:
    """Widen a finished mask by the margin learned from the user's corrections.

    On a flat balloon it only grows over the balloon's interior, and not at
    all when the interior is not recognised: the fill must not reach the outline.
    """
    if pixels <= 0 or not np.any(mask):
        return mask
    size = 2 * int(pixels) + 1
    grown = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)))
    if fill_color is not None:
        interior = balloon_interior(rgb, mask, selection, fill_color)
        if interior is None:
            return mask
        grown = np.where(interior, grown, 0).astype(np.uint8)
    return cv2.bitwise_or(mask, grown)


def _fill_enclosed(region: np.ndarray) -> np.ndarray:
    """Binary hole filling: add background areas that do not reach the edge."""
    background = (~region).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(background, 4)
    height, width = region.shape
    filled = region.copy()
    for label in range(1, count):
        x, y, w, h, _ = stats[label]
        if x == 0 or y == 0 or x + w >= width or y + h >= height:
            continue
        filled |= labels == label
    return filled


def guard_flat_balloon(
    rgb: np.ndarray,
    mask: np.ndarray,
    letters: np.ndarray,
    selection: np.ndarray,
    fill_color,
    max_removed_fraction: float = 0.35,
    fallback: np.ndarray | None = None,
) -> np.ndarray:
    """Remove mask pixels outside the balloon interior (its outline, the art).

    When the guard would remove a large part of the mask the balloon was
    not recognised (open contour, gradient paper); ``fallback`` is returned
    then (the unchanged mask when it is None).
    """
    if not np.any(mask):
        return mask
    if fallback is None:
        fallback = mask
    interior = balloon_interior(rgb, letters, selection, fill_color)
    if interior is None:
        return fallback
    guarded = np.where(interior, mask, 0).astype(np.uint8)
    # Mask islands seeded by network letters that never reach the interior
    # are letters it saw in the art around the balloon (white speed lines, a
    # web of highlights). Dropping them says nothing about whether the
    # balloon was recognised, so they do not count as removed.
    count, labels = cv2.connectedComponents((mask > 0).astype(np.uint8), connectivity=8)
    reaching = np.unique(labels[interior & (mask > 0)])
    seeded = np.unique(labels[letters > 0])
    stray = np.setdiff1d(seeded[seeded > 0], reaching)
    before = np.count_nonzero((mask > 0) & ~np.isin(labels, stray))
    removed = before - np.count_nonzero(guarded)
    if removed > before * max_removed_fraction:
        return fallback
    return guarded


GRADIENT_RING = 6
GRADIENT_MAX_ERROR = 5.0
GRADIENT_MIN_RANGE = 12.0


def _quadratic_terms(xs: np.ndarray, ys: np.ndarray, scale: float) -> np.ndarray:
    u, v = xs / scale, ys / scale
    return np.stack([np.ones_like(u), u, v, u * u, u * v, v * v], axis=1)


def fit_balloon_gradient(rgb: np.ndarray, mask: np.ndarray) -> list[list[float]] | None:
    """Fit a smooth colour surface around the mask, for gradient balloons.

    The surface is fitted on a thin ring just outside the mask. When the
    ring is explained by a quadratic per channel (a flat or gradient
    balloon, not art or a translucent window), the coefficients are
    returned; filling with them keeps the gradient exactly, where LaMa
    would invent texture. Returns None otherwise.
    """
    inside = mask > 0
    if np.count_nonzero(inside) < 20:
        return None
    grown = cv2.dilate(inside.astype(np.uint8), np.ones((2 * GRADIENT_RING + 1,) * 2, np.uint8)) > 0
    ring = grown & ~inside
    ys, xs = np.nonzero(ring)
    if ys.size < 200:
        return None
    # The ring must surround the text: touching the crop edge means the
    # surroundings are not fully seen.
    height, width = mask.shape
    if ys.min() == 0 or xs.min() == 0 or ys.max() == height - 1 or xs.max() == width - 1:
        return None
    scale = float(max(height, width))
    terms = _quadratic_terms(xs.astype(np.float64), ys.astype(np.float64), scale)
    values = rgb[ys, xs].astype(np.float64)
    coefficients, *_ = np.linalg.lstsq(terms, values, rcond=None)
    error = np.abs(terms @ coefficients - values).max(axis=1)
    if np.percentile(error, 95) > GRADIENT_MAX_ERROR or np.mean(error) > GRADIENT_MAX_ERROR / 2:
        return None
    # The colour must actually vary across the ring (flat areas are already
    # solid filled), and the mask must not be much larger than the ring that
    # supports the fit, so the surface is not extrapolated far.
    fitted = terms @ coefficients
    if np.max(fitted.max(axis=0) - fitted.min(axis=0)) < GRADIENT_MIN_RANGE:
        return None
    if np.count_nonzero(inside) > 3 * ys.size:
        return None
    return [[float(value) for value in row] for row in coefficients.T] + [[scale]]


def render_balloon_gradient(gradient, height: int, width: int, offset_x: int = 0, offset_y: int = 0) -> np.ndarray:
    """RGB uint8 image of a fitted gradient; offsets are relative to the fit."""
    *channels, (scale,) = gradient
    ys, xs = np.mgrid[offset_y:offset_y + height, offset_x:offset_x + width]
    terms = _quadratic_terms(xs.ravel().astype(np.float64), ys.ravel().astype(np.float64), scale)
    rendered = terms @ np.asarray(channels, np.float64).T
    return np.clip(np.rint(rendered), 0, 255).astype(np.uint8).reshape(height, width, 3)


def keep_components_near(mask: np.ndarray, letters: np.ndarray, distance: int) -> np.ndarray:
    """Keep the connected parts of ``mask`` within ``distance`` px of a letter."""
    if not np.any(mask) or not np.any(letters):
        return mask
    near = cv2.dilate((letters > 0).astype(np.uint8), np.ones((2 * distance + 1,) * 2, np.uint8)) > 0
    count, labels = cv2.connectedComponents((mask > 0).astype(np.uint8), connectivity=8)
    touching = np.zeros(count, bool)
    touching[np.unique(labels[near & (mask > 0)])] = True
    touching[0] = False
    return np.where(touching[labels], mask, 0).astype(mask.dtype)


def protect_drawn_lines(
    rgb: np.ndarray, mask: np.ndarray, letters: np.ndarray, fill_color, contrast: float = 60.0,
) -> np.ndarray:
    """Remove balloon outline strokes from a flat-fill mask.

    Ink that contrasts with the balloon paper and forms long, sparse strokes
    (zigzag outlines of spiky or thought balloons, open or closed) is never
    filled, except where the network marked letters touching it.
    """
    if fill_color is None or not np.any(mask) or not np.any(letters):
        return mask
    colour = np.asarray(fill_color, np.float32).reshape(1, 1, 3)
    ink = (channels_norm(rgb.astype(np.float32) - colour) > contrast).astype(np.uint8)
    lettering = (letters > 0).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(lettering, 8)
    if count <= 1:
        return mask
    sizes = np.minimum(stats[1:, cv2.CC_STAT_HEIGHT], stats[1:, cv2.CC_STAT_WIDTH] * 2)
    # Upper quartile: the dots of an ellipsis must not shrink the glyph size.
    glyph_size = float(np.percentile(sizes[stats[1:, cv2.CC_STAT_AREA] >= 20], 75)) if np.any(
        stats[1:, cv2.CC_STAT_AREA] >= 20) else float(np.percentile(sizes, 75))
    # Ink outside the letters only: a letter touching the outline must not
    # join it into one long component.
    near_letters = cv2.dilate(lettering, np.ones((3, 3), np.uint8)) > 0
    strokes = ink & ~near_letters
    count, labels, stats, _ = cv2.connectedComponentsWithStats(strokes.astype(np.uint8), 8)
    if count <= 1:
        return mask
    extent = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT])
    fill = stats[:, cv2.CC_STAT_AREA] / np.maximum(1, stats[:, cv2.CC_STAT_WIDTH] * stats[:, cv2.CC_STAT_HEIGHT])
    drawn = (extent > LINE_LENGTH_FACTOR * glyph_size) & (fill < LINE_MAX_FILL)
    drawn[0] = False
    if not np.any(drawn):
        return mask
    # Include the anti-aliased edge of the stroke.
    lines = cv2.dilate(drawn[labels].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    lines &= ~near_letters
    return np.where(lines, 0, mask).astype(mask.dtype)


def paper_around_letters(rgb, letters, fill_color, inner=14, outer=26, tolerance=30.0):
    """Share of the ring around the letters that has the balloon colour.

    Letters in a balloon sit on paper: a band a little way out from them is
    mostly fill colour. Outlined sound effects drawn over art have only their
    thin outline in that colour; the band beyond it is artwork.
    """
    letters = np.asarray(letters) > 0
    if not np.any(letters) or fill_color is None:
        return None
    mask = letters.astype(np.uint8)
    near = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * inner + 1,) * 2)) > 0
    far = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * outer + 1,) * 2)) > 0
    ring = far & ~near
    ring[[0, -1], :] = False
    ring[:, [0, -1]] = False
    if np.count_nonzero(ring) < 64:
        return None
    distance = np.linalg.norm(
        rgb[ring].astype(np.float32) - np.asarray(fill_color, np.float32)[None, :], axis=1,
    )
    return float(np.mean(distance <= tolerance))


def complete_dashes(rgb, mask, letters, fill_color, selection, contrast=60.0):
    """Add the dashes («——», a long vertical stroke) that end a line.

    The network marks only the start of a long dash, or none of it. A dash
    is a straight, thin ink stroke on the balloon paper that starts next to
    the letters; a balloon outline is curved or runs off the crop.
    """
    letters = np.asarray(letters) > 0
    if fill_color is None or not np.any(letters):
        return mask
    count, _, stats, _ = cv2.connectedComponentsWithStats(letters.astype(np.uint8), 8)
    big = stats[1:, cv2.CC_STAT_AREA] >= 20
    if not np.any(big):
        return mask
    sizes = np.minimum(stats[1:, cv2.CC_STAT_HEIGHT], stats[1:, cv2.CC_STAT_WIDTH] * 2)[big]
    glyph_size = float(np.percentile(sizes, 75))
    colour = np.asarray(fill_color, np.float32).reshape(1, 1, 3)
    ink = (channels_norm(rgb.astype(np.float32) - colour) > contrast).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    if count <= 1:
        return mask
    near = cv2.dilate(
        letters.astype(np.uint8),
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(0.6 * glyph_size) + 1,) * 2),
    ) > 0
    near_ids = np.unique(labels[near & (ink > 0)])
    reach = cv2.dilate((selection > 0).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    height, width = ink.shape
    result = mask.copy()
    added = np.zeros(ink.shape, bool)
    for label in near_ids:
        if label == 0:
            continue
        x, y, w, h, area = stats[label]
        on_edge = x == 0 or y == 0 or x + w >= width or y + h >= height
        # A long stroke running off the crop is more likely a frame line.
        if on_edge and max(w, h) > 4 * glyph_size:
            continue
        component = labels == label
        if not np.any(component & reach):
            continue
        points = np.column_stack(np.nonzero(component))[:, ::-1].astype(np.float32)
        (_, _), (side_a, side_b), _ = cv2.minAreaRect(points)
        length, thickness = max(side_a, side_b), max(1.0, min(side_a, side_b))
        # Dashes follow the writing: horizontal or vertical. The straight
        # pieces of a zigzag outline run diagonally.
        vx, vy = cv2.fitLine(points, cv2.DIST_L2, 0, 0.01, 0.01)[:2, 0]
        angle = float(np.degrees(np.arctan2(abs(vy), abs(vx))))
        if 20.0 < angle < 70.0:
            continue
        if length < 1.2 * glyph_size or length > 8 * glyph_size:
            continue
        if thickness > max(6.0, 0.3 * glyph_size) or area < 0.6 * length * thickness:
            continue
        # Most of a dash lies outside the letters the network found.
        if np.count_nonzero(component & letters) > 0.5 * area:
            continue
        added |= component
    if np.any(added):
        grown = cv2.dilate(added.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        result = np.where(grown, 255, result).astype(mask.dtype)
    return result
