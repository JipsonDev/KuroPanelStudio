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
# Fewest dashes that make a dashed outline.
MIN_DASHES = 5
# With fewer than this many they must also fill half of the way round.
ENOUGH_DASHES = 8
MAX_DASHES = 900
# Part of the way round that may be missing without a letter covering it.
MAX_OPEN = 0.15


@dataclass(frozen=True)
class StrokeVote:
    """Boolean HxW arrays plus the local paper colour (Lab), if any."""

    letters: np.ndarray
    drawing: np.ndarray
    paper: np.ndarray | None
    # Area enclosed by the outline, when its shape was recognised.
    inside: np.ndarray | None = None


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


def _dashed_outline(ink: np.ndarray, letters: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    """Dashes that go round the lettering, and the area they enclose.

    One by one they look like «-», «l», «i» or a full stop, and the network
    marks them. Together they lie flat on one convex curve, on every side, with
    the lettering inside. A letter on that curve pokes inwards: it is dropped.
    """
    none = np.zeros_like(letters), None
    count, labels, stats, centres = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    if count < MIN_DASHES + 1:
        return none
    limit = 0.45 * max(ink.shape)
    longest = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT])
    # An outline is not farther from its text than the text is wide.
    rows, columns = np.nonzero(letters)
    reach = 60 + max(np.ptp(rows), np.ptp(columns))
    near = (centres[:, 1] > rows.min() - reach) & (centres[:, 1] < rows.max() + reach)
    near &= (centres[:, 0] > columns.min() - reach) & (centres[:, 0] < columns.max() + reach)
    candidates = np.flatnonzero(near & (stats[:, cv2.CC_STAT_AREA] >= 6) & (longest <= limit))
    candidates = candidates[candidates > 0]
    if len(candidates) > MAX_DASHES:  # a screentone, not an outline
        return none
    dashes = []
    for label in candidates:
        x, y, w, h, area = (int(value) for value in stats[label])
        patch = np.pad((labels[y:y + h, x:x + w] == label).astype(np.uint8), 1)
        width = 2.0 * float(cv2.distanceTransform(patch, cv2.DIST_L2, 5).max())
        if width > 14 or longest[label] < 0.8 * width:
            continue
        rows, columns = np.nonzero(patch)
        points = np.column_stack((columns + x - 1, rows + y - 1)).astype(np.float32)
        dashes.append(_Dash(label, centres[label], points, width))
    # Drop what cannot be on the outline, from the outside in: letters that
    # poke inwards first, then whole layers of strokes of the page beyond it.
    layers = 0
    for _ in range(40):
        if len(dashes) < MIN_DASHES or layers >= 5:
            break
        outer = cv2.convexHull(np.concatenate([dash.points for dash in dashes]))
        corners = {tuple(point) for point in outer.reshape(-1, 2)}
        depth = [_depth(dash, outer) for dash in dashes]
        flat = [deep <= dash.width + 2.5 for deep, dash in zip(depth, dashes)]
        poking = [not lies and any(tuple(point) in corners for point in dash.points) for lies, dash in zip(flat, dashes)]
        if any(poking):
            dashes = [dash for dash, out in zip(dashes, poking) if not out]
            continue
        ring = [dash for dash, lies in zip(dashes, flat) if lies]
        ring = _alike(ring)
        if _goes_round(ring, outer):
            hull = cv2.convexHull(np.concatenate([dash.points for dash in ring]))
            inside = _rounded_out(hull, np.concatenate([dash.points for dash in ring]), letters.shape)
            outline = np.isin(labels, [dash.label for dash in ring])
            rest = letters & ink & ~outline
            if not np.any(rest) or np.mean(inside[rest]) < 0.85 or _open_share(ring, rest) > MAX_OPEN:
                return none
            width = float(np.median([dash.width for dash in ring]))
            size = 2 * int(np.ceil(width + 1.5)) + 1
            disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
            return outline, cv2.erode(np.pad(inside, 1), disc)[1:-1, 1:-1] > 0
        dashes = [dash for dash, lies in zip(dashes, flat) if not lies]
        layers += 1
    return none


@dataclass(frozen=True)
class _Dash:
    label: int
    centre: np.ndarray
    points: np.ndarray
    width: float


def _depth(dash: _Dash, hull: np.ndarray) -> float:
    """How far into the hull the dash reaches (px)."""
    corners = hull.reshape(-1, 2).astype(np.float32)
    side = np.roll(corners, -1, axis=0) - corners
    normal = np.column_stack((-side[:, 1], side[:, 0])) / np.maximum(np.linalg.norm(side, axis=1), 1e-3)[:, None]
    gaps = np.abs(((dash.points[:, None] - corners[None]) * normal[None]).sum(2))
    return float(gaps.min(axis=1).max())


def _alike(ring: list[_Dash]) -> list[_Dash]:
    """The dashes as thick as most of them."""
    if not ring:
        return ring
    usual = float(np.median([dash.width for dash in ring]))
    return [dash for dash in ring if abs(dash.width - usual) <= max(2.5, 0.35 * usual)]


def _goes_round(ring: list[_Dash], hull: np.ndarray) -> bool:
    if len(ring) < MIN_DASHES:
        return False
    if len(ring) < ENOUGH_DASHES:
        length = sum(max(np.ptp(dash.points[:, 0]), np.ptp(dash.points[:, 1])) for dash in ring)
        if length < 0.4 * cv2.arcLength(hull, True):
            return False
    x, y, w, h = cv2.boundingRect(hull)
    # Measured on a circle: a flat balloon has few dashes at its ends.
    points = np.concatenate([dash.points for dash in ring])
    offsets = (points - (x + w / 2, y + h / 2)) / (max(1, w), max(1, h))
    sectors = ((np.arctan2(offsets[:, 1], offsets[:, 0]) + np.pi) / (2 * np.pi) * 12).astype(int) % 12
    return len(np.unique(sectors)) >= 9


def _open_share(ring: list[_Dash], letters: np.ndarray) -> float:
    """Part of the way round without dashes, where no letter covers them.

    Rows of full stops also have marks on every side, but few between rows.
    """
    middle = np.mean([dash.centre for dash in ring], axis=0)
    ring = sorted(ring, key=lambda dash: np.arctan2(*(dash.centre - middle)[::-1]))
    covered = cv2.dilate(letters.astype(np.uint8), np.ones((13, 13), np.uint8)) > 0
    gaps, hidden, total = [], [], 0.0
    for dash, following in zip(ring, ring[1:] + ring[:1]):
        apart = np.linalg.norm(dash.points[:, None] - following.points[None], axis=2)
        start, end = np.unravel_index(int(np.argmin(apart)), apart.shape)
        steps = np.linspace(dash.points[start], following.points[end], 12)[1:-1].astype(int)
        gaps.append(float(apart[start, end]))
        hidden.append(bool(np.any(covered[steps[:, 1], steps[:, 0]])))
        total += gaps[-1] + float(np.ptp(dash.points, axis=0).max())
    usual = float(np.median(gaps))
    return sum(gap for gap, under in zip(gaps, hidden) if not under and gap > 2 * usual + 4) / max(total, 1.0)


def _rounded_out(hull: np.ndarray, edge: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    """The hull, filled; on an oval, with the arcs that lettering hides."""
    inside = np.zeros(shape, np.uint8)
    cv2.fillConvexPoly(inside, hull.astype(np.int32), 1)
    # Only the points of the edge that are really on the hull tell its shape.
    rim = np.zeros(shape, np.uint8)
    cv2.polylines(rim, [hull.astype(np.int32)], True, 1)
    off = cv2.distanceTransform(1 - rim, cv2.DIST_L2, 5)
    rows, columns = edge[:, 1].astype(int), edge[:, 0].astype(int)
    points = edge[off[rows, columns] <= 1.5].astype(np.float32)
    if len(points) < 30:
        return inside
    (cx, cy), axes, angle = cv2.fitEllipseDirect(points)
    a, b = axes[0] / 2, axes[1] / 2
    if not np.isfinite((cx, cy, a, b)).all() or min(a, b) < 8 or max(a, b) > max(shape):
        return inside
    turn = np.deg2rad(angle)
    u = (points[:, 0] - cx) * np.cos(turn) + (points[:, 1] - cy) * np.sin(turn)
    v = (points[:, 1] - cy) * np.cos(turn) - (points[:, 0] - cx) * np.sin(turn)
    level = np.sqrt((u / a) ** 2 + (v / b) ** 2)
    miss = np.abs(level - 1) * np.hypot(u, v) / np.maximum(level, 1e-3)
    if np.percentile(miss, 90) > 2.0:
        return inside
    oval = np.zeros(shape, np.uint8)
    cv2.ellipse(oval, ((cx, cy), axes, angle), 1, -1)
    if np.count_nonzero(oval) > 1.25 * np.count_nonzero(inside):
        return inside
    return inside | oval


def closed_balloon(lab: np.ndarray, letters: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """Paper colour and inside of a plain balloon the lettering fills to the edge.

    There the ring around the letters is outline and art, and
    ``local_paper`` cannot read it. The paper between the letters can still be
    followed up to an edge that is smooth and round, or a rectangle. The contour
    of an outlined letter has an edge too, but always at the same distance.
    """
    scale = min(1.0, max(0.6, _glyph_size(letters) / USUAL_GLYPH))
    distance = cv2.distanceTransform((~letters).astype(np.uint8), cv2.DIST_L2, 5)
    around = cv2.convexHull(np.column_stack(np.nonzero(letters)[::-1]).astype(np.int32))
    within = np.zeros(letters.shape, np.uint8)
    cv2.fillConvexPoly(within, around, 1)
    between = (within > 0) & (distance > 1.5) & (distance < 7)
    if np.count_nonzero(between) < 40:
        return None
    middle = np.median(lab[between], axis=0)
    close = channels_norm(lab - middle.astype(np.float32)) < 40
    if np.mean(close[between]) < 0.6:
        return None
    middle = np.median(lab[between & close], axis=0)
    alike = channels_norm(lab - middle.astype(np.float32)) < PAPER_CONTRAST
    count, labels, stats, _ = cv2.connectedComponentsWithStats((alike & ~letters).astype(np.uint8), connectivity=4)
    if count < 2:
        return None
    largest = int(np.argmax(np.bincount(labels[between], minlength=count)[1:])) + 1
    x, y, w, h = (int(value) for value in stats[largest, :4])
    if x == 0 or y == 0 or x + w >= letters.shape[1] or y + h >= letters.shape[0]:
        return None
    # Letters that reach the outline split the paper: every piece counts.
    right, bottom = stats[:, 0] + stats[:, 2], stats[:, 1] + stats[:, 3]
    ours = (stats[:, 0] > 0) & (stats[:, 1] > 0) & (right < letters.shape[1]) & (bottom < letters.shape[0])
    ours &= np.bincount(labels[within > 0], minlength=count) >= 0.4 * stats[:, cv2.CC_STAT_AREA]
    ours[largest] = True
    ours[0] = False
    pieces = ours[labels]
    edges = cv2.findContours(pieces.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    edge = np.concatenate(edges).reshape(-1, 2)
    hull = cv2.convexHull(edge)
    if np.any(hull.min(axis=(0, 1)) <= 0) or np.any(hull.max(axis=(0, 1)) >= np.array(letters.shape[::-1]) - 1):
        return None
    inside = np.zeros(letters.shape, np.uint8)
    cv2.fillConvexPoly(inside, hull, 1)
    # The network may have marked the outline as well: look at the rest.
    core = letters & (cv2.erode(inside, np.ones((9, 9), np.uint8)) > 0)
    if np.mean(inside[letters]) < 0.7 or not np.any(core) or np.mean((pieces | letters)[inside > 0]) < 0.85:
        return None
    # A wavy or spiky outline only reaches its hull at the tips. Elsewhere the
    # paper goes all the way, except where a letter covers the edge.
    rim = np.zeros(letters.shape, np.uint8)
    cv2.polylines(rim, [hull], True, 1)
    near = cv2.dilate(pieces.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    lettered = cv2.dilate(core.astype(np.uint8), np.ones((17, 17), np.uint8)) > 0
    if np.mean(near[rim > 0]) < 0.35 or np.mean((near | lettered)[rim > 0]) < 0.88:
        return None
    reach = cv2.distanceTransform((~core).astype(np.uint8), cv2.DIST_L2, 5)[rim > 0]
    low, high = np.percentile(reach, (15, 90))
    if high < CONTOUR_REACH * scale and high - low < 6 * scale:
        return None
    # The black line round a white halo is part of the letter, and the network
    # marks it almost all the way. It never does so with the outline of a balloon.
    beside = cv2.dilate((letters & (inside == 0)).astype(np.uint8), np.ones((11, 11), np.uint8)) > 0
    if np.mean(beside[rim > 0]) > 0.8:
        return None
    paper = np.empty_like(lab)
    paper[:] = middle
    inside = _rounded_out(hull, edge, letters.shape)
    return paper, cv2.erode(inside, np.ones((3, 3), np.uint8)) > 0


def _wavy_dashes(ink: np.ndarray, letters: np.ndarray) -> np.ndarray:
    """Dashes that go round the lettering, as a boolean array.

    Looser than ``_dashed_outline``, for clouds: only the middle of each dash
    has to be near one convex curve. It says which dashes are outline, but not
    what they enclose.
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
        near, chosen = _along_centres(dashes, hull)
        if _centres_go_round(chosen, hull):
            outline = np.isin(labels, [dash[0] for dash in chosen])
            inside = np.zeros(letters.shape, np.uint8)
            cv2.fillConvexPoly(inside, hull.astype(np.int32), 1)
            rest = letters & ~outline
            return outline if np.any(rest) and np.mean(inside[rest]) >= 0.9 else none
        dashes = [dash for dash, close in zip(dashes, near) if not close]
    return none


def _along_centres(dashes: list, hull: np.ndarray) -> tuple[list[bool], list]:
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


def _centres_go_round(chosen: list, hull: np.ndarray) -> bool:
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


def _vote_inside(
    ink: np.ndarray, letters: np.ndarray, selection: np.ndarray, inside: np.ndarray,
    dashed: np.ndarray, closed: bool, paper: np.ndarray, trusted: bool = True,
) -> StrokeVote:
    """The balloon is known: its edge is drawing and its text is completed.

    Without ``trusted`` marks only whole rows of characters count as text.
    """
    glyph = _glyph_size(letters & inside)
    kept = letters & inside
    reach = cv2.dilate((np.asarray(selection) > 0).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats((ink & inside).astype(np.uint8), 8)
    marked = np.bincount(labels[letters], minlength=count) >= 0.1 * stats[:, cv2.CC_STAT_AREA]
    if not trusted:
        marked[:] = False
    marked[0] = False
    whole = np.bincount(labels[reach], minlength=count) >= 0.9 * stats[:, cv2.CC_STAT_AREA]
    rim = inside & (cv2.erode(inside.astype(np.uint8), np.ones((3, 3), np.uint8)) == 0)
    on_edge = np.bincount(labels[rim], minlength=count) > 0
    text = marked | (whole & _in_rows(labels, stats, marked, on_edge, glyph))
    if closed:
        # Dashes and thick lines reach a little inwards: only their rim shows.
        depth = cv2.distanceTransform(np.pad(inside.astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        deepest = np.zeros(count, np.float32)
        np.maximum.at(deepest, labels[ink & inside], depth[ink & inside])
        edge = np.bincount(labels[inside & (depth < 1.5)], minlength=count) > 0
        shallow = edge & (deepest <= 4.5)
        shallow[0] = False
        text &= ~shallow
        kept &= ~cv2.dilate(shallow[labels].astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    kept |= text[labels]
    if closed:
        drawing = ~inside | shallow[labels]
        # Lettering of the box that is clearly out of this balloon.
        away = cv2.distanceTransform((~inside).astype(np.uint8), cv2.DIST_L2, 5) > 8
        count, labels = cv2.connectedComponents(letters.astype(np.uint8), connectivity=8)
        apart = np.bincount(labels[away], minlength=count) >= 0.95 * np.bincount(labels.ravel(), minlength=count)
        apart[0] = False
        kept |= apart[labels]
        drawing &= ~(cv2.dilate(apart[labels].astype(np.uint8), np.ones((15, 15), np.uint8)) > 0) | inside
    else:
        # The page goes on beyond the dashes: only their band is drawing.
        band = cv2.dilate(dashed.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        size = 2 * int(np.ceil(3 * cv2.distanceTransform(dashed.astype(np.uint8), cv2.DIST_L2, 5).max())) + 3
        disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        edge = (cv2.dilate(inside.astype(np.uint8), disc) > 0) & ~inside
        drawing = band | (edge & ink)
        kept |= letters & ~edge & ~inside & ~band
        drawing &= ~(cv2.dilate(kept.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) | ~inside
    return StrokeVote(kept & ~drawing, drawing, paper, inside)


def _in_rows(
    labels: np.ndarray, stats: np.ndarray, marked: np.ndarray, on_edge: np.ndarray, glyph: float,
) -> np.ndarray:
    """Strokes the network missed that continue a line of text, or make one.

    A face, a heart or a flourish in the balloon stands on its own. Strokes that
    come in from the outline (spikes) do not make a line by themselves.
    """
    count = len(stats)
    glyph = max(glyph, 1.0)
    w, h = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]
    sized = (h <= 1.6 * glyph) & (w <= 2.5 * glyph) & ~marked
    sized[0] = False
    tall = sized & ~on_edge & (np.maximum(w, h) >= 0.45 * glyph)
    found = np.zeros(count, bool)
    if not np.any(sized):
        return found
    strokes = ((sized | marked)[labels]).astype(np.uint8)
    across, down = 2 * int(0.3 * glyph) + 1, 2 * int(0.18 * glyph) + 1
    for size in ((across, 1), (1, down)):
        groups, joined = cv2.connectedComponents(cv2.dilate(strokes, np.ones(size[::-1], np.uint8)), connectivity=8)
        pairs = np.unique(np.stack((labels[strokes > 0], joined[strokes > 0])), axis=1)
        reading = np.bincount(pairs[1][marked[pairs[0]]], minlength=groups) > 0
        long = np.bincount(pairs[1][tall[pairs[0]]], minlength=groups) >= 4
        found[pairs[0][(reading | long)[pairs[1]]]] = True
    return found & sized


def vote_by_shape(rgb: np.ndarray, selection: np.ndarray) -> StrokeVote:
    """Letters and outline without the network, from the balloon's shape alone.

    For the boxes it did not look at, or where it read nothing. Unless the
    outline is recognised, both come back empty.
    """
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    nothing = np.zeros(lab.shape[:2], bool)
    unknown = StrokeVote(nothing, nothing.copy(), None)
    chosen = np.asarray(selection) > 0
    if np.count_nonzero(chosen) < 100:
        return unknown
    colours = lab[chosen]
    paper = np.median(colours, axis=0)
    near = np.linalg.norm(colours - paper, axis=1) < PAPER_CONTRAST
    if np.mean(near) < 0.4:
        return unknown
    plain = np.empty_like(lab)
    plain[:] = np.median(colours[near], axis=0)
    ink = channels_norm(lab - plain) > INK_CONTRAST
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    whole = np.bincount(labels[chosen], minlength=count) == stats[:, cv2.CC_STAT_AREA]
    whole &= stats[:, cv2.CC_STAT_AREA] >= 12
    whole[0] = False
    guess = whole[labels]
    if not np.any(guess):
        guess = ink & chosen
        if not np.any(guess):
            return unknown
    balloon = closed_balloon(lab, guess)
    if balloon is None:
        # Letters joined to the outline are not whole strokes of the box.
        balloon = closed_balloon(lab, ink & chosen)
    dashed, inside = (unknown.drawing, balloon[1]) if balloon is not None else _dashed_outline(ink, guess)
    if inside is None:
        return unknown
    return _vote_inside(ink, guess, selection, inside, dashed, balloon is not None, plain, trusted=False)


def apply_known_balloon(mask: np.ndarray, vote: StrokeVote) -> np.ndarray:
    """Finish a uint8 mask with what the vote is sure of.

    Later steps can lose a line of text that sits close to the outline. In a
    balloon recognised by its shape every letter is known, so none is left.
    """
    if vote.inside is not None:
        letters = cv2.dilate(vote.letters.astype(np.uint8) * 255, np.ones((5, 5), np.uint8))
        mask = cv2.bitwise_or(mask, letters)
    mask[vote.drawing] = 0
    return mask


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
        return vote_by_shape(rgb, selection)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    paper = local_paper(lab, letters)
    balloon = closed_balloon(lab, letters)
    if paper is None and balloon is not None:
        paper = balloon[0]
    if paper is None:
        return StrokeVote(letters, nothing, None)
    ink = channels_norm(lab - paper) > INK_CONTRAST
    dashed, inside = (nothing, balloon[1]) if balloon is not None else _dashed_outline(ink, letters)
    if inside is not None:
        return _vote_inside(ink, letters, selection, inside, dashed, balloon is not None, paper)
    dashed = _wavy_dashes(ink, letters)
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
