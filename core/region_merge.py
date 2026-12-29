"""Join several text boxes into one, in reading order."""
from __future__ import annotations

import copy

# What was measured for the old rectangle and means nothing in the new one.
_GEOMETRY_STATE = ("layout_snapshot", "balloon_layout_snapshot", "text_overflow", "font_size")


def merge_regions(ordered: list[dict]) -> dict:
    """One box around all, with the identity and look of the first."""
    if len(ordered) < 2:
        raise ValueError("Hacen falta al menos dos cajas")
    merged = copy.deepcopy(ordered[0])
    left = min(int(region["x"]) for region in ordered)
    top = min(int(region["y"]) for region in ordered)
    merged.update(
        x=left, y=top,
        width=max(int(region["x"]) + int(region["width"]) for region in ordered) - left,
        height=max(int(region["y"]) + int(region["height"]) for region in ordered) - top,
    )

    def joined(name: str, separator: str) -> str:
        return separator.join(filter(None, (str(region.get(name) or "").strip() for region in ordered)))

    merged["text"] = joined("text", "\n")
    finals = [str(region.get("translation") or region.get("applied_text") or "").strip() for region in ordered]
    # A box still in the original language must not end up inside a translation.
    complete = all(finals) and all(
        region.get("translation_completed") or final != str(region.get("text") or "").strip()
        for region, final in zip(ordered, finals))
    merged["translation"] = " ".join(finals) if complete else ""
    merged["applied_text"] = merged["translation"] or merged["text"]
    merged["translation_completed"] = complete
    merged["typeset_completed"] = bool(complete and merged.get("style"))
    merged["typeset_box_manual"] = False
    merged.pop("machine_translation", None)
    # Everything inside was read already: nothing to pay again.
    read = all(not region.get("ocr_stale") and str(region.get("text") or "").strip() for region in ordered)
    merged.update(ocr_checked=read, ocr_completed=read, ocr_stale=not read)
    for name in _GEOMETRY_STATE:
        merged.pop(name, None)
    return merged
