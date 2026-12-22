"""Learn typesetting and cleaning habits from the user's own corrections.

Nothing here is sent anywhere: the memory is one JSON file on the user's
computer, split by typography project. It is example based. A corrected box
becomes an example (what the box is like, how the user left it) and a new box
takes the choices most similar boxes agree on. That works from the third
correction, can be explained ("por 6 correcciones tuyas") and can be forgotten,
which training a network on one person's edits could not offer.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
from pathlib import Path
from statistics import median

import cv2
import numpy as np

# Style values that are always chosen, voted and applied together.
STYLE_GROUPS = {
    "font": ("font_family", "font_file", "font_weight", "italic"),
    "case": ("text_case",),
    "color": ("text_color",),
    "stroke": ("stroke_width", "stroke_color"),
    "size": ("font_size",),
}
# The groups a font role of the project sets at once.
ROLE_GROUPS = ("font", "case", "color", "size")

SUGGEST_COUNT, SUGGEST_AGREEMENT = 3, 0.7
# Without a person looking at each box the evidence has to be stronger.
AUTOMATIC_COUNT, AUTOMATIC_AGREEMENT = 5, 0.8
SIMILAR_ENOUGH = 0.35
NEAREST = 15
SIZE_TOLERANCE = 0.12
MAX_EXAMPLES = 1500

MAX_GROWTH = 6
NEAR_MASK = 14
CLEANING_WINDOW = 30
CLEANING_CORRECTIONS = 3
# Applying a mask untouched says less than correcting it: most are not checked.
UNTOUCHED_WEIGHT = 0.35


def example_id(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:16]


def changed_groups(keys) -> list[str]:
    keys = set(keys)
    return [group for group, names in STYLE_GROUPS.items() if keys.intersection(names)]


def mark_manual(region: dict, groups) -> None:
    """Remember in the box itself what the user chose, so undo forgets it too."""
    groups = [group for group in STYLE_GROUPS if group in set(groups) | set(region.get("user_style", []))]
    if groups:
        region["user_style"] = groups
    learned = [group for group in region.get("learned_style", []) if group not in groups]
    if learned:
        region["learned_style"] = learned
    else:
        region.pop("learned_style", None)


def paper_tone(rgb: np.ndarray, box: tuple[int, int, int, int]) -> int | None:
    """Typical brightness of the box: separates white balloons from dark ones."""
    x, y, width, height = (int(value) for value in box)
    crop = rgb[max(0, y):max(0, y + height), max(0, x):max(0, x + width), :3]
    if crop.size == 0:
        return None
    step = max(1, min(crop.shape[:2]) // 64)
    return int(np.median(crop[::step, ::step].max(axis=2)))


def region_text(region: dict) -> str:
    return str(region.get("applied_text") or region.get("translation") or region.get("text") or "").strip()


def features(region: dict, page_width: int) -> dict:
    text = region_text(region)
    page_width = max(1, int(page_width or 0) or 1)
    width, height = max(1, int(region.get("width", 1))), max(1, int(region.get("height", 1)))
    detected = str(region.get("balloon_kind_detected") or region.get("balloon_kind") or "dialogue")
    return {
        "detected": detected,
        "kind": str(region.get("balloon_kind") or "dialogue"),
        "area": round(math.log2(max(1e-5, width * height / page_width ** 2)), 3),
        "aspect": round(math.log2(width / height), 3),
        "shout": bool(set(text) & set("!！")),
        "trailing": text.endswith(("...", "…")),
        "tone": region.get("paper_tone"),
    }


def similarity(first: dict, second: dict) -> float:
    distance = (0.5 * (first["area"] - second["area"])) ** 2
    distance += (0.4 * (first["aspect"] - second["aspect"])) ** 2
    distance += 1.44 * (first["shout"] != second["shout"])
    distance += 0.16 * (first["trailing"] != second["trailing"])
    if first.get("tone") is not None and second.get("tone") is not None:
        distance += 1.44 * (abs(first["tone"] - second["tone"]) > 90)
    return math.exp(-distance)


def needed_growth(automatic: np.ndarray, final: np.ndarray, applied: int = 0,
                  rgb: np.ndarray | None = None, fill_color=None) -> int | None:
    """Pixels the automatic mask should have grown, or None if it cannot tell.

    A brush is wider than what it repairs, so on a flat balloon only the ink
    under the stroke counts. A stroke far from the mask is a missed letter:
    growing the mask would never reach it.
    """
    automatic, final = np.asarray(automatic) > 8, np.asarray(final) > 8
    if not automatic.any():
        return None
    added = final & ~automatic
    if np.count_nonzero(added) >= 12:
        distance = cv2.distanceTransform((~automatic).astype(np.uint8), cv2.DIST_L2, 5)
        near = added & (distance <= NEAR_MASK)
        percentile = 50
        if rgb is not None and fill_color is not None:
            colour = np.asarray(fill_color[:3], np.float32)
            near &= np.linalg.norm(rgb[..., :3].astype(np.float32) - colour, axis=2) > 28
            percentile = 90
        if np.count_nonzero(near) < 12:
            return None
        extra = int(math.ceil(float(np.percentile(distance[near], percentile))))
        return min(MAX_GROWTH, applied + extra)
    removed = np.count_nonzero(automatic & ~final)
    if removed:
        # Erasing a face or a line inside the mask says nothing about its
        # margin, unless a learned margin is what took it.
        return max(0, applied - 2) if applied else None
    return applied


class CorrectionMemory:
    """Per-project examples, persisted as one small JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._dirty = False
        self.data = {"version": 1, "automatic": True, "projects": {}}
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(stored, dict) and isinstance(stored.get("projects"), dict):
                self.data.update(stored)
        except (OSError, ValueError):
            pass

    @staticmethod
    def project_key(project_type: str, project: str) -> str:
        return f"{project_type}/{project}" if project_type and project else "general"

    def _bucket(self, project: str, section: str) -> dict:
        return self.data["projects"].setdefault(project, {}).setdefault(section, {})

    def _examples(self, project: str, section: str) -> dict:
        return self.data["projects"].get(project, {}).get(section, {})

    @property
    def automatic(self) -> bool:
        return bool(self.data.get("automatic", True))

    def set_automatic(self, enabled: bool) -> None:
        self.data["automatic"] = bool(enabled)
        self._dirty = True

    def save(self) -> None:
        with self._lock:
            if not self._dirty:
                return
            content = json.dumps(self.data, ensure_ascii=False, separators=(",", ":"))
            self._dirty = False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        try:
            temporary.write_text(content, encoding="utf-8")
            temporary.replace(self.path)
        except OSError:
            self._dirty = True  # a full disk must not interrupt editing

    def forget(self, project: str) -> None:
        with self._lock:
            if self.data["projects"].pop(project, None) is not None:
                self._dirty = True

    def counts(self, project: str) -> tuple[int, int]:
        """(corrected boxes, corrected masks) the project has taught."""
        typesetting = self._examples(project, "typesetting").values()
        cleaning = self._examples(project, "cleaning").values()
        return (sum(not item.get("kept") for item in typesetting),
                sum(bool(item.get("corrected")) for item in cleaning))

    # Typesetting ---------------------------------------------------------

    def learn_region(self, project: str, identity: str, region: dict, page_width: int,
                     kept: bool = False) -> None:
        """Store, refresh or withdraw the example of one box.

        ``kept`` is for boxes exported as the program left them: that is the
        user agreeing with the defaults, and it stops a few exceptions from
        becoming the rule.
        """
        manual = bool(region.get("user_style") or region.get("balloon_kind_manual"))
        with self._lock:
            examples = self._bucket(project, "typesetting")
            if not manual and not kept:
                previous = examples.get(identity)
                if previous is not None and not previous.get("kept"):
                    del examples[identity]  # undone by the user
                    self._dirty = True
                return
            style = region.get("style") if isinstance(region.get("style"), dict) else {}
            if not style or not region_text(region):
                return
            size = float(style.get("font_size_requested", style.get("font_size", 0)) or 0)
            example = {
                **features(region, page_width),
                "style": {name: style[name] for names in STYLE_GROUPS.values() for name in names
                          if name in style and name != "font_size"},
                "role": str(region.get("font_role", "")),
                # Relative to the page, so it survives another resolution.
                "size": round(size / max(1, page_width), 5) if size else None,
            }
            if not manual:
                example["kept"] = True
            if examples.get(identity) == example:
                return
            examples.pop(identity, None)
            examples[identity] = example
            self._dirty = True
            while len(examples) > MAX_EXAMPLES:
                oldest = next((key for key, item in examples.items() if item.get("kept")), next(iter(examples)))
                del examples[oldest]

    def _neighbours(self, project: str, wanted: dict, field: str, exclude: str) -> list[tuple[float, dict]]:
        with self._lock:
            examples = [item for key, item in self._examples(project, "typesetting").items()
                        if key != exclude and item.get(field) == wanted[field]]
        scored = [(similarity(wanted, item), item) for item in examples]
        scored = [pair for pair in scored if pair[0] >= SIMILAR_ENOUGH]
        # Stable sort over newest first: between equals, the latest habit wins.
        return sorted(reversed(scored), key=lambda pair: -pair[0])[:NEAREST]

    @staticmethod
    def _vote(neighbours, value_of, count: int, agreement: float):
        votes: dict = {}
        for weight, item in neighbours:
            value = value_of(item)
            if value is not None:
                entry = votes.setdefault(value, [0.0, 0])
                entry[0] += weight
                entry[1] += 1
        if not votes:
            return None, 0
        value, (weight, supporters) = max(votes.items(), key=lambda pair: pair[1][0])
        if supporters < count or weight < agreement * sum(entry[0] for entry in votes.values()):
            return None, 0
        return value, supporters

    def suggest_kind(self, project: str, identity: str, region: dict, page_width: int,
                     automatic: bool = False) -> tuple[str, int] | None:
        """Another balloon kind than the detected one, if that is what the user does."""
        if region.get("balloon_kind_manual"):
            return None
        count, agreement = ((AUTOMATIC_COUNT, AUTOMATIC_AGREEMENT) if automatic
                            else (SUGGEST_COUNT, SUGGEST_AGREEMENT))
        neighbours = self._neighbours(project, features(region, page_width), "detected", identity)
        kind, supporters = self._vote(neighbours, lambda item: item["kind"], count, agreement)
        if kind is None or kind == region.get("balloon_kind", "dialogue"):
            return None
        return kind, supporters

    def suggest_style(self, project: str, identity: str, region: dict, page_width: int,
                      automatic: bool = False, roles=()) -> dict | None:
        """``{"style", "role", "groups", "count"}`` with only what would change."""
        count, agreement = ((AUTOMATIC_COUNT, AUTOMATIC_AGREEMENT) if automatic
                            else (SUGGEST_COUNT, SUGGEST_AGREEMENT))
        neighbours = self._neighbours(project, features(region, page_width), "kind", identity)
        current = region.get("style") if isinstance(region.get("style"), dict) else {}
        locked = set(region.get("user_style", []))
        style, groups, evidence, role = {}, [], [], None
        for group, names in STYLE_GROUPS.items():
            if group in locked or group == "size":
                continue

            def value_of(item, group=group, names=names):
                if any(name not in item["style"] for name in names):
                    return None
                values = tuple(item["style"][name] for name in names)
                return (*values, item.get("role", "")) if group == "font" else values

            winner, supporters = self._vote(neighbours, value_of, count, agreement)
            if winner is None:
                continue
            values = dict(zip(names, winner))
            if group == "font" and winner[-1] and winner[-1] not in roles:
                continue  # the project no longer has that role
            if all(current.get(name) == value for name, value in values.items()):
                continue
            style.update(values)
            groups.append(group)
            evidence.append(supporters)
            if group == "font":
                role = winner[-1]
        if "size" not in locked:
            sizes = [(weight, item["size"]) for weight, item in neighbours if item.get("size")]
            if len(sizes) >= count:
                centre = median(size for _weight, size in sizes)
                close = [pair for pair in sizes if abs(pair[1] - centre) <= SIZE_TOLERANCE * centre]
                if (len(close) >= count
                        and sum(pair[0] for pair in close) >= agreement * sum(pair[0] for pair in sizes)):
                    size = max(6, min(300, round(median(pair[1] for pair in close) * page_width)))
                    present = int(current.get("font_size_requested", current.get("font_size", 0)) or 0)
                    if abs(size - present) > max(1, 0.04 * size):
                        style["font_size"] = size
                        groups.append("size")
                        evidence.append(len(close))
        if not groups:
            return None
        return {"style": style, "role": role, "groups": groups, "count": min(evidence)}

    # Cleaning ------------------------------------------------------------

    @staticmethod
    def cleaning_context(method: str) -> str:
        return "flat" if method == "solid_fill" else "art"

    def learn_mask(self, project: str, identity: str, method: str, growth: int, corrected: bool) -> None:
        with self._lock:
            examples = self._bucket(project, "cleaning")
            examples.pop(identity, None)
            examples[identity] = {"context": self.cleaning_context(method), "growth": int(growth),
                                  "corrected": bool(corrected)}
            while len(examples) > MAX_EXAMPLES:
                del examples[next(iter(examples))]
            self._dirty = True

    def mask_growth(self, project: str) -> dict[str, int]:
        """Extra mask margin, in pixels, per background; empty when none is needed."""
        with self._lock:
            examples = list(self._examples(project, "cleaning").values())
        result = {}
        for context in ("flat", "art"):
            recent = [item for item in examples if item["context"] == context][-CLEANING_WINDOW:]
            if sum(item["corrected"] for item in recent) < CLEANING_CORRECTIONS:
                continue
            weighted = sorted((item["growth"], 1.0 if item["corrected"] else UNTOUCHED_WEIGHT) for item in recent)
            half, total = sum(weight for _growth, weight in weighted) / 2, 0.0
            for growth, weight in weighted:
                total += weight
                if total >= half:
                    if growth > 0:
                        result[context] = min(MAX_GROWTH, growth)
                    break
        return result


def union_on_canvas(entries: list[dict], box: tuple[int, int, int, int]) -> np.ndarray:
    """All masks of ``entries`` that fall in ``box`` (x1, y1, x2, y2), merged."""
    x1, y1, x2, y2 = box
    canvas = np.zeros((max(0, y2 - y1), max(0, x2 - x1)), np.uint8)
    for entry in entries:
        mask = np.asarray(entry["mask"])
        ex, ey = int(entry["x"]), int(entry["y"])
        left, top = max(x1, ex), max(y1, ey)
        right, bottom = min(x2, ex + mask.shape[1]), min(y2, ey + mask.shape[0])
        if right > left and bottom > top:
            view = canvas[top - y1:bottom - y1, left - x1:right - x1]
            np.maximum(view, mask[top - ey:bottom - ey, left - ex:right - ex], out=view)
    return canvas


def save_training_sample(folder: Path, identity: str, rgb: np.ndarray, automatic: np.ndarray,
                         final: np.ndarray, limit: int = 300) -> None:
    """Keep a corrected mask as image, automatic mask and corrected mask.

    The program only learns a margin from them; the pictures are what a later
    fine-tuning of the segmentation network would need.
    """
    folder = Path(folder)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for name, image in (("pagina", cv2.cvtColor(rgb[..., :3], cv2.COLOR_RGB2BGR)),
                            ("automatica", automatic), ("corregida", final)):
            done, encoded = cv2.imencode(".png", image)
            if done:
                (folder / f"{identity}-{name}.png").write_bytes(encoded.tobytes())
        stored = sorted(folder.glob("*-corregida.png"), key=lambda path: path.stat().st_mtime)
        for path in stored[:max(0, len(stored) - limit)]:
            for old in folder.glob(f"{path.name.split('-')[0]}-*.png"):
                old.unlink(missing_ok=True)
    except OSError:
        pass  # samples are a bonus; cleaning goes on without them
