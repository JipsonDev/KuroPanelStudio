"""Balloons cut by the join between two consecutive pages of a strip.

A tall webtoon strip is saved as several pages, and a balloon that crosses
the cut is detected as two boxes: the bottom of one page and the top of the
next. Read separately, each half holds the halves of the same lines and the
OCR returns fragments. Here both halves are pasted back together, read once,
and the text goes to the larger half; the other half keeps its box (so it is
still cleaned) with no text of its own.
"""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from PIL import Image

SEAM_PARTNER_KEY = "seam_partner"
SEAM_CHILD_KEY = "seam_child"   # the half that holds no text of its own
STITCHED_MAX_AGE_DAYS = 7
EDGE_MARGIN = 6
MIN_OVERLAP = 0.5


def _box(region: dict) -> tuple[int, int, int, int]:
    return (int(region.get("x", 0)), int(region.get("y", 0)),
            max(1, int(region.get("width", 0))), max(1, int(region.get("height", 0))))


def seam_pairs(pages: list[tuple[str, tuple[int, int], list[dict]]],
               margin: int = EDGE_MARGIN, min_overlap: float = MIN_OVERLAP) -> list[tuple]:
    """Return ``((upper_key, upper_region), (lower_key, lower_region))`` pairs.

    ``pages`` are consecutive pages in reading order with their size; a box
    must touch the bottom edge of one page, its partner the top edge of the
    next, and they must share at least ``min_overlap`` of the narrower width.
    Each box joins one partner at most: the best-overlapping one.
    """
    pairs = []
    for (upper_key, (upper_width, upper_height), upper_regions), (lower_key, (lower_width, _), lower_regions) in zip(pages, pages[1:]):
        if upper_width != lower_width:
            continue  # pages of different widths were not cut from one strip
        bottoms = [region for region in upper_regions if sum(_box(region)[1::2]) >= upper_height - margin]
        tops = [region for region in lower_regions if _box(region)[1] <= margin]
        taken: set[int] = set()
        for upper in bottoms:
            ux, _, uw, _ = _box(upper)
            best, best_share = None, min_overlap
            for lower in tops:
                if id(lower) in taken:
                    continue
                lx, _, lw, _ = _box(lower)
                shared = min(ux + uw, lx + lw) - max(ux, lx)
                share = shared / min(uw, lw)
                if share >= best_share:
                    best, best_share = lower, share
            if best is not None:
                taken.add(id(best))
                pairs.append(((upper_key, upper), (lower_key, best)))
    return pairs


def stitch(upper_image: Image.Image, upper: dict, lower_image: Image.Image, lower: dict) -> Image.Image:
    """Paste the two halves over their common column range, as they were before the cut."""
    ux, uy, uw, uh = _box(upper)
    lx, ly, lw, lh = _box(lower)
    left, right = min(ux, lx), max(ux + uw, lx + lw)
    top_part = upper_image.convert("RGB").crop((left, uy, right, min(upper_image.height, uy + uh)))
    bottom_part = lower_image.convert("RGB").crop((left, 0, right, min(lower_image.height, ly + lh)))
    joined = Image.new("RGB", (right - left, top_part.height + bottom_part.height), "white")
    joined.paste(top_part, (0, 0))
    joined.paste(bottom_part, (0, top_part.height))
    return joined


def stitched_file(upper_path: Path, upper: dict, lower_path: Path, lower: dict,
                  directory: Path | None = None) -> Path:
    """Write the joined crop once; the same name and date keep the OCR cache valid."""
    signature = []
    for path, region in ((upper_path, upper), (lower_path, lower)):
        stat = Path(path).stat()
        signature.append(f"{Path(path).resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{_box(region)}")
    name = hashlib.sha256("\n".join(signature).encode("utf-8")).hexdigest()[:24] + ".png"
    folder = Path(directory or Path(tempfile.gettempdir()) / "kuropanel-seams")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    if not target.exists():
        with Image.open(upper_path) as top, Image.open(lower_path) as bottom:
            joined = stitch(top, upper, bottom, lower)
        temporary = target.with_suffix(".tmp.png")
        joined.save(temporary)
        temporary.replace(target)
    return target


def purge_stitched_files(directory: Path | None = None, max_age_days: int = STITCHED_MAX_AGE_DAYS) -> int:
    """Delete joined crops older than ``max_age_days``; returns how many."""
    import time
    folder = Path(directory or Path(tempfile.gettempdir()) / "kuropanel-seams")
    limit, removed = time.time() - max_age_days * 86400, 0
    try:
        files = list(folder.glob("*.png"))
    except OSError:
        return 0
    for path in files:
        try:
            if path.stat().st_mtime < limit:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def anchor_first(upper: dict, lower: dict) -> tuple[dict, dict]:
    """The half that receives the text (the taller one; the upper on a tie) and the other."""
    return (lower, upper) if _box(lower)[3] > _box(upper)[3] else (upper, lower)


def join_boxes(anchor: dict, other: dict, anchor_size: tuple[int, int], other_size: tuple[int, int],
               anchor_is_upper: bool) -> None:
    """Grow the half that holds the text over its other half, across the join.

    The two halves of a cut balloon are one balloon to the reader: its text
    is set in the whole of it. The other half keeps its own box, with no
    text, so its page is still cleaned. Pages are centred on each other.
    """
    x, y, width, height = _box(anchor)
    other_x, other_y, other_width, other_height = _box(other)
    other_x += (anchor_size[0] - other_size[0]) // 2
    other_y += anchor_size[1] if anchor_is_upper else -other_size[1]
    left, top = min(x, other_x), min(y, other_y)
    right = max(x + width, other_x + other_width)
    bottom = max(y + height, other_y + other_height)
    anchor.update(x=left, y=top, width=right - left, height=bottom - top)


SPILLED_KEY = "spilled"   # a copy of a neighbour's box, drawn on this page too


def spilled_regions(pages: list[tuple[str, int, int]], index: int, regions: dict,
                    styles: dict | None = None, skip: str | None = None) -> list[dict]:
    """Copies of the neighbours' text boxes that cross the join into page ``index``.

    A strip is saved as several pages, and a box placed over a balloon cut by
    the join belongs to one of them. Its text has to be drawn on both, so the
    neighbour's box is copied in this page's coordinates (pages are centred on
    each other, as in the strip). ``pages`` are ``(key, width, height)`` in
    reading order; ``skip`` leaves one neighbour out, for the page being
    edited, whose own boxes are already on screen.
    """
    if not 0 <= index < len(pages):
        return []
    _key, width, height = pages[index]
    found = []
    for other, down in ((index - 1, True), (index + 1, False)):
        if not 0 <= other < len(pages) or pages[other][0] == skip:
            continue
        other_key, other_width, other_height = pages[other]
        typography = dict(((styles or {}).get(other_key) or {}).get("typography", {}))
        shift_x = (width - other_width) // 2
        shift_y = -other_height if down else height
        for region in regions.get(other_key, []):
            if region.get(SPILLED_KEY) or not bool(region.get("visible", True)):
                continue
            if not str(region.get("applied_text", "")).strip():
                continue
            top = int(region.get("y", 0))
            bottom = top + int(region.get("height", 0))
            if (down and bottom <= other_height) or (not down and top >= 0):
                continue
            copy = dict(region)
            copy.update(x=int(region.get("x", 0)) + shift_x, y=top + shift_y)
            copy["style"] = {**typography, **dict(region.get("style", {}))}
            copy[SPILLED_KEY] = True
            found.append(copy)
    return found


def with_spilled(pages: list[tuple[str, int, int]], regions: dict, styles: dict | None = None) -> dict:
    """``regions`` with, for every page, the neighbours' boxes that reach into it."""
    regions = {key: [item for item in items if not item.get(SPILLED_KEY)] for key, items in regions.items()}
    joined = {key: list(items) for key, items in regions.items()}
    for index, (key, _width, _height) in enumerate(pages):
        extra = spilled_regions(pages, index, regions, styles)
        if extra:
            joined[key] = list(regions.get(key, [])) + extra
    return joined


SEAM_CONTEXT = 300


def crosses_join(region: dict, page_height: int) -> bool:
    """A box read with its other half, or one that goes past the top or bottom of its page."""
    _x, y, _width, height = _box(region)
    return bool(region.get(SEAM_PARTNER_KEY)) or int(region.get("y", 0)) < 0 or y + height > page_height


def page_with_context(page_path: Path, above: Path | None, below: Path | None,
                      context: int = SEAM_CONTEXT, directory: Path | None = None) -> tuple[Path, int]:
    """The page with a band of its neighbours pasted above and below, and the band's height above.

    Half a balloon gives the cleaner half the evidence: letters next to the
    join were left behind, while the same balloon in one image came out
    clean. Neighbours of another width are left out.
    """
    signature = []
    for path in (page_path, above, below):
        if path is not None:
            stat = Path(path).stat()
            signature.append(f"{Path(path).resolve()}|{stat.st_mtime_ns}|{stat.st_size}")
        else:
            signature.append("-")
    name = "ctx-" + hashlib.sha256(f"{context}\n{chr(10).join(signature)}".encode("utf-8")).hexdigest()[:24] + ".png"
    folder = Path(directory or Path(tempfile.gettempdir()) / "kuropanel-seams")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    with Image.open(page_path) as page:
        page = page.convert("RGB")
        bands = []
        for path, from_bottom in ((above, True), (below, False)):
            band = None
            if path is not None:
                with Image.open(path) as neighbour:
                    if neighbour.width == page.width:
                        size = min(context, neighbour.height)
                        box = (0, neighbour.height - size, neighbour.width, neighbour.height) if from_bottom \
                            else (0, 0, neighbour.width, size)
                        band = neighbour.convert("RGB").crop(box)
            bands.append(band)
        top = bands[0].height if bands[0] is not None else 0
        if not target.exists():
            joined = Image.new("RGB", (page.width, top + page.height + (bands[1].height if bands[1] else 0)), "white")
            if bands[0] is not None:
                joined.paste(bands[0], (0, 0))
            joined.paste(page, (0, top))
            if bands[1] is not None:
                joined.paste(bands[1], (0, top + page.height))
            temporary = target.with_suffix(".tmp.png")
            joined.save(temporary, compress_level=1)
            temporary.replace(target)
    return target, top


def without_context(result: dict, top: int, page_height: int) -> dict:
    """Bring a cleaning made on ``page_with_context`` back to the page: shifted and cut to it."""
    def cut(item: dict) -> dict | None:
        y = int(item["y"]) - top
        pixels, mask = item.get("pixels"), item.get("mask")
        rows = (mask if mask is not None else pixels).shape[0]
        first, last = max(0, -y), min(rows, page_height - y)
        if last <= first:
            return None
        cut_item = dict(item, y=y + first)
        origin = item.get("gradient_origin")
        if origin is not None:
            cut_item["gradient_origin"] = [origin[0], int(origin[1]) - top]
        if pixels is not None:
            cut_item["pixels"] = pixels[first:last].copy()
        if mask is not None:
            if not mask[first:last].any():
                return None
            cut_item["mask"] = mask[first:last].copy()
        return cut_item

    restored = dict(result)
    for name in ("patches", "review_entries", "entries"):
        if name in result:
            restored[name] = [kept for kept in (cut(item) for item in result[name]) if kept is not None]
    if "targets" in result:
        restored["targets"] = [dict(target, y=int(target["y"]) - top) if "y" in target else dict(target)
                               for target in result["targets"]]
    for entry in [*restored.get("review_entries", []), *restored.get("entries", [])]:
        target = entry.get("target")
        if isinstance(target, dict) and "y" in target:
            entry["target"] = dict(target, y=int(target["y"]) - top)
    return restored
