"""What is still missing in a chapter, box by box."""
from __future__ import annotations

from core.retouch_layers import patch_layer
from core.workflow_status import page_workflow_status


def overlaps_any(patch: dict, targets: list[dict]) -> bool:
    height, width = patch["pixels"].shape[:2]
    left, top = int(patch["x"]), int(patch["y"])
    return any(
        min(left + width, int(target["x"]) + int(target["width"])) > max(left, int(target["x"]))
        and min(top + height, int(target["y"]) + int(target["height"])) > max(top, int(target["y"]))
        for target in targets
    )


def uncleaned_regions(regions: list[dict], clean_result: dict | None) -> list[dict]:
    """Boxes no automatic cleaning has touched; brush strokes do not count."""
    automatic = [patch for patch in (clean_result or {}).get("patches", []) if patch_layer(patch) == "automatic"]
    return [region for region in regions if not any(_belongs(patch, region) for patch in automatic)]


def _belongs(patch: dict, region: dict) -> bool:
    """The middle of one inside the other: the patch of a neighbour only grazes."""
    height, width = patch["pixels"].shape[:2]
    left, top = int(patch["x"]), int(patch["y"])
    x, y, w, h = (int(region[name]) for name in ("x", "y", "width", "height"))
    return (x <= left + width / 2 <= x + w and y <= top + height / 2 <= y + h) or (
        left <= x + w / 2 <= left + width and top <= y + h / 2 <= top + height)


def merge_cleaning(previous: dict | None, result: dict) -> dict:
    """Add new patches; only the automatic ones of the same boxes are replaced."""
    targets = result.get("targets", [])
    kept = [patch for patch in (previous or {}).get("patches", [])
            if patch_layer(patch) != "automatic" or not overlaps_any(patch, targets)]
    return {**result, "patches": [*kept, *result.get("patches", [])]}


def chapter_issues(pages: list[tuple[str, list[dict], dict | None]]) -> dict[str, list[tuple[str, str]]]:
    """Unfinished boxes as ``{kind: [(page key, region id), …]}`` in chapter order.

    A step nobody has started in the whole chapter is a choice, not an oversight:
    who only cleans is not warned about every untranslated box.
    """
    found: dict[str, list[tuple[str, str]]] = {"translation": [], "cleaning": [], "overflow": []}
    translated = cleaned = False
    for key, regions, clean in pages:
        shown = [region for region in regions if region.get("visible", True)]
        for region in shown:
            place = (key, str(region.get("id", "")))
            own_text = str(region.get("text") or "").strip() and not (
                region.get("seam_child") or region.get("repeated_caption"))
            if own_text:
                if page_workflow_status([region])["translated"]:
                    translated = True
                else:
                    found["translation"].append(place)
            if region.get("text_overflow"):
                found["overflow"].append(place)
        has_patches = bool((clean or {}).get("patches"))
        cleaned = cleaned or has_patches
        if shown and not has_patches:
            found["cleaning"].append((key, str(shown[0].get("id", ""))))
    if not translated:
        found["translation"].clear()
    if not cleaned:
        found["cleaning"].clear()
    return {kind: places for kind, places in found.items() if places}
