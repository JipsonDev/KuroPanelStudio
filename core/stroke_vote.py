"""Decide, stroke by stroke, what is lettering and what is balloon outline.

The segmentation network rarely takes a balloon outline for text: on real
pages it marks over 90 % of the ink of a letter and almost none of an outline.
The damage came later, from the steps that widen its marks to cover contours
and glows: looking at pixels one by one they cannot tell a halo from the line
the letters sit next to.

Here the ink around the letters is split into whole strokes and each stroke is
decided at once from the network's marks and its shape. The strokes that are
drawing become a zone no later step may erase.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from core.channel_ops import channels_norm

# Ring (px from the letters) where the paper of the balloon is read, and the
# area beyond it. Both shrink with lettering smaller than USUAL_GLYPH.
PAPER_RING = (4, 9)
BEYOND_RING = (10, 20)
USUAL_GLYPH = 30
# Lab distance at which a pixel is no longer paper, and becomes ink.
PAPER_CONTRAST = 22.0
INK_CONTRAST = 26.0
# Lettering in a balloon: most of that ring, and a fair part of the area
# beyond it, is paper. Sound effects over art fail one of them. Measured on
# 77 real boxes and 168 drawn balloons.
MIN_RING_PAPER = 0.8
MIN_PAPER_BEYOND = 0.42
# So clean a ring is paper even when the outline follows right after it.
CLEAN_RING_PAPER = 0.92
CONTOUR_REACH = 15
# A stroke is drawing when it is longer than this many glyphs...
MIN_EXTENT = 1.25
# ...the network marked less than this part of it...
MAX_MARKED = 0.8
# ...and this part lies farther than HUGGING px (more in giant lettering) from
# any letter. The contour of an outlined letter hugs it all the way round.
HUGGING = 8
HUGGING_SHARE = 0.15
MAX_HUGGING = 16
MIN_APART = 0.25
# Smallest letter mark (px) believed right beside a drawn stroke.
MIN_SPECK = 12


@dataclass(frozen=True)
class StrokeVote:
    """Boolean HxW arrays plus the local paper colour (Lab), if any."""

    letters: np.ndarray
    drawing: np.ndarray
    paper: np.ndarray | None


def local_paper(lab: np.ndarray, letters: np.ndarray) -> np.ndarray | None:
    """Colour of the paper around the letters, or None when they sit on art."""
    distance = cv2.distanceTransform((~letters).astype(np.uint8), cv2.DIST_L2, 5)
    scale = min(1.0, max(0.6, _glyph_size(letters) / USUAL_GLYPH))
    ring = (distance > PAPER_RING[0] * scale) & (distance <= PAPER_RING[1] * scale)
    if np.count_nonzero(ring) < 40:
        return None
    middle = np.median(lab[ring], axis=0)
    usable = ring & (channels_norm(lab - middle.astype(np.float32)) < 60)
    window = (61, 61)
    weight = cv2.blur(usable.astype(np.float32), window)
    paper = np.stack(
        [cv2.blur(lab[..., channel] * usable, window) for channel in range(3)], axis=-1,
    ) / np.maximum(weight[..., None], 1e-3)
    paper[weight < 0.004] = middle
    alike = channels_norm(lab - paper) < PAPER_CONTRAST
    clean = float(np.mean(alike[ring]))
    if clean < MIN_RING_PAPER:
        return None
    beyond = (distance > BEYOND_RING[0] * scale) & (distance <= BEYOND_RING[1] * scale)
    if not np.any(beyond):
        return None
    _, labels = cv2.connectedComponents((alike & (distance <= 40) & ~letters).astype(np.uint8), connectivity=4)
    reached = np.zeros(int(labels.max()) + 1, bool)
    reached[np.unique(labels[ring])] = True
    reached[0] = False
    region = reached[labels]
    if np.mean(region[beyond]) >= MIN_PAPER_BEYOND:
        return paper
    # The contour of an outlined letter is a clean ring as well, but only a band.
    if clean >= CLEAN_RING_PAPER and np.percentile(distance[region], 98) > CONTOUR_REACH * scale:
        return paper
    return None


def _glyph_size(letters: np.ndarray) -> float:
    _, _, stats, _ = cv2.connectedComponentsWithStats(letters.astype(np.uint8), 8)
    stats = stats[1:][stats[1:, cv2.CC_STAT_AREA] >= 20]
    if not len(stats):
        return 0.0
    # Upper quartile: the dots of an ellipsis must not shrink the glyph size.
    # A line whose letters run together is still one glyph tall.
    return float(np.percentile(np.minimum(stats[:, cv2.CC_STAT_HEIGHT], stats[:, cv2.CC_STAT_WIDTH] * 2), 75))


def text_dashes(ink: np.ndarray, letters: np.ndarray, selection: np.ndarray) -> np.ndarray:
    """Ink strokes that are the dash of a line («——»), as a boolean array."""
    added = np.zeros(ink.shape, bool)
    ink = ink.astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(letters.astype(np.uint8), 8)
    big = stats[1:, cv2.CC_STAT_AREA] >= 20
    if not np.any(big):
        return added
    sizes = np.minimum(stats[1:, cv2.CC_STAT_HEIGHT], stats[1:, cv2.CC_STAT_WIDTH] * 2)[big]
    glyph_size = float(np.percentile(sizes, 75))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    if count <= 1:
        return added
    near = cv2.dilate(
        letters.astype(np.uint8),
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(0.6 * glyph_size) + 1,) * 2),
    ) > 0
    near_ids = np.unique(labels[near & (ink > 0)])
    reach = cv2.dilate((selection > 0).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    height, width = ink.shape
    for label in near_ids:
        if label == 0:
            continue
        x, y, w, h, area = stats[label]
        on_edge = x == 0 or y == 0 or x + w >= width or y + h >= height
        # A long stroke running off the crop is more likely a frame line.
        if on_edge and max(w, h) > 4 * glyph_size:
            continue
        if max(w, h) < 0.8 * glyph_size:
            continue
        box = np.s_[y:y + h, x:x + w]
        component = labels[box] == label
        if not np.any(component & reach[box]):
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
        if np.count_nonzero(component & letters[box]) > 0.5 * area:
            continue
        added[box] |= component
    return added


def _dashed_outline(ink: np.ndarray, letters: np.ndarray) -> np.ndarray:
    """Dashes that go round the lettering, as a boolean array.

    One by one they look like «-», «l» or «i», and the network marks them.
    Together they lie on one convex curve, along it, on every side, with the
    lettering inside.
    """
    none = np.zeros_like(letters)
    count, labels, stats, centres = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    if count < 10:
        return none
    dashes = []
    limit = 0.25 * max(ink.shape)
    for label in range(1, count):
        x, y, w, h, area = (int(value) for value in stats[label])
        if area < 8 or max(w, h) > limit:
            continue
        rows, columns = np.nonzero(labels[y:y + h, x:x + w] == label)
        points = np.column_stack((columns, rows)).astype(np.float32)
        _, (a, b), _ = cv2.minAreaRect(points)
        long, short = max(a, b) + 1, min(a, b) + 1
        if long < 1.6 * short or area < 0.5 * long * short:
            continue
        direction = cv2.fitLine(points, cv2.DIST_L2, 0, 0.01, 0.01).ravel()[:2]
        dashes.append((label, centres[label], direction, long))
    # Strokes of the page beyond the balloon can lie outside the outline:
    # peel them off, a layer at a time.
    for _ in range(4):
        if len(dashes) < 8:
            return none
        hull = cv2.convexHull(np.array([dash[1] for dash in dashes], np.float32))
        near, chosen = _along_hull(dashes, hull)
        if _goes_round(chosen, hull):
            outline = np.isin(labels, [dash[0] for dash in chosen])
            inside = np.zeros(letters.shape, np.uint8)
            cv2.fillConvexPoly(inside, hull.astype(np.int32), 1)
            rest = letters & ~outline
            return outline if np.any(rest) and np.mean(inside[rest]) >= 0.9 else none
        dashes = [dash for dash, close in zip(dashes, near) if not close]
    return none


def _along_hull(dashes: list, hull: np.ndarray) -> tuple[list[bool], list]:
    """Which dashes are on the hull, and those that also follow its direction."""
    length = float(np.median([dash[3] for dash in dashes]))
    corners = hull.reshape(-1, 2)
    side = np.roll(corners, -1, axis=0) - corners
    size = np.maximum(np.linalg.norm(side, axis=1), 1e-3)
    near, chosen = [], []
    for dash in dashes:
        _, centre, direction, long = dash
        along = np.clip(((centre - corners) * side).sum(1) / size ** 2, 0, 1)
        gaps = np.linalg.norm(corners + along[:, None] * side - centre, axis=1)
        nearest = int(np.argmin(gaps))
        near.append(bool(gaps[nearest] <= max(3.0, 0.35 * length)))
        if near[-1] and long <= 2.5 * length and abs(float(np.dot(direction, side[nearest] / size[nearest]))) >= 0.8:
            chosen.append(dash)
    return near, chosen


def _goes_round(chosen: list, hull: np.ndarray) -> bool:
    if len(chosen) < 8:
        return False
    x, y, w, h = cv2.boundingRect(hull)
    # Measured on a circle: a flat balloon has few dashes at its ends.
    offsets = (np.array([dash[1] for dash in chosen]) - (x + w / 2, y + h / 2)) / (max(1, w), max(1, h))
    sectors = ((np.arctan2(offsets[:, 1], offsets[:, 0]) + np.pi) / (2 * np.pi) * 8).astype(int) % 8
    return len(np.unique(sectors)) >= 7


def _plain_line(patch: np.ndarray, width: float) -> bool:
    """Whether a marked patch covers no more than a stretch of a line this thick."""
    rows, columns = np.nonzero(patch)
    return rows.size <= 1.7 * np.hypot(np.ptp(rows) + 1, np.ptp(columns) + 1) * width


def vote_strokes(
    rgb: np.ndarray, letters: np.ndarray, selection: np.ndarray, segmented: np.ndarray | None = None,
    marks: np.ndarray | None = None,
) -> StrokeVote:
    """Split the ink near the letters into lettering and drawing.

    ``segmented`` marks the pixels the network looked at. Ink outside it has no
    vote and does not count against a stroke. ``marks`` is all the network
    marked, before choosing the letters of the box. Over art (no paper around the
    letters) nothing is decided and the letters return unchanged.
    """
    letters = np.asarray(letters) > 0
    nothing = np.zeros_like(letters)
    if not np.any(letters):
        return StrokeVote(letters, nothing, None)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    paper = local_paper(lab, letters)
    if paper is None:
        return StrokeVote(letters, nothing, None)
    ink = channels_norm(lab - paper) > INK_CONTRAST
    dashed = _dashed_outline(ink, letters)
    if np.any(dashed):
        # The network marks a little more than the ink: lift that fringe too.
        fringe = cv2.dilate(dashed.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        letters = letters & ~(fringe & ~(ink & ~dashed))
    glyph = _glyph_size(letters)
    if glyph <= 0:
        return StrokeVote(letters, dashed, paper)
    seen = np.ones_like(letters) if segmented is None else segmented
    marks = letters if marks is None else (np.asarray(marks) > 0) & ~dashed

    # Outlines the network marked in part: the whole stroke says it is a line.
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    voted = np.bincount(labels[ink & seen], minlength=count)
    marked = np.bincount(labels[ink & marks], minlength=count)
    extent = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT])
    doubtful = (marked > 0) & (marked < MAX_MARKED * voted) & (extent > MIN_EXTENT * glyph)
    doubtful[0] = False
    for label in np.flatnonzero(doubtful):
        x, y, w, h = (int(value) for value in stats[label, :4])
        area = np.s_[y:y + h, x:x + w]
        stroke = labels[area] == label
        line = stroke & ~marks[area]
        inner = cv2.distanceTransform(np.pad(line.astype(np.uint8), 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
        ridge = inner[line & (inner >= cv2.dilate(inner, np.ones((3, 3), np.uint8)))]
        width = 2.0 * float(np.median(ridge)) if ridge.size else 1.0
        if width > 0.35 * glyph:  # a mass of art, not a line
            continue
        pieces, piece_labels = cv2.connectedComponents((marks[area] & stroke).astype(np.uint8), connectivity=8)
        for piece in range(1, pieces):
            patch = piece_labels == piece
            grown = cv2.dilate(patch.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
            # A stretch of the line goes on at both ends; a letter that only
            # touches it, or crosses it, does not.
            ends = cv2.connectedComponents((grown & line & ~patch).astype(np.uint8), connectivity=8)[0] - 1
            if ends >= 2 and _plain_line(patch, width):
                letters[area] &= ~grown
            elif np.mean(selection[area][patch] > 0) >= 0.9:
                letters[area] |= patch
    if not np.any(letters):
        return StrokeVote(letters, ink | dashed, paper)

    # What is left once the letters are lifted: long strokes that part from them.
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    rest = ink & (cv2.dilate(letters.astype(np.uint8), disc) == 0)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(rest.astype(np.uint8), 8)
    distance = cv2.distanceTransform((~letters).astype(np.uint8), cv2.DIST_L2, 5)
    apart = np.bincount(labels[rest & (distance > min(MAX_HUGGING, max(HUGGING, HUGGING_SHARE * glyph)))], minlength=count)
    extent = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT])
    voted = np.bincount(labels[rest & seen], minlength=count)
    marked = np.bincount(labels[rest & marks], minlength=count)
    drawn = (extent > MIN_EXTENT * glyph) & (apart >= MIN_APART * stats[:, cv2.CC_STAT_AREA])
    # A whole stroke the network marks is lettering, even if it was left out
    # of this box's letters (another line, a giant character).
    drawn &= marked < MAX_MARKED * np.maximum(voted, 1)
    drawn[0] = False
    drawing = drawn[labels]
    if np.any(drawing):
        drawing &= ~text_dashes(ink & ~dashed, letters, selection)
    drawing |= dashed
    # Specks of the network's marks left on a line would nick it.
    count, labels, stats, _ = cv2.connectedComponentsWithStats(letters.astype(np.uint8), 8)
    specks = np.zeros(count, bool)
    specks[np.unique(labels[cv2.dilate(drawing.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0])] = True
    specks &= stats[:, cv2.CC_STAT_AREA] < MIN_SPECK
    specks[0] = False
    drawing |= specks[labels] & ink
    letters = letters & ~specks[labels]
    # Its anti-aliased edge, but never the edge of a letter that touches it.
    drawing = cv2.dilate(drawing.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    drawing &= cv2.dilate(letters.astype(np.uint8), np.ones((3, 3), np.uint8)) == 0
    return StrokeVote(letters, drawing, paper)
