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

MAX_TRANSLATIONS = 600
# In each request: enough to show a habit, few enough not to cost.
MAX_LESSONS, RECENT_LESSONS = 12, 4

MAX_GROWTH = 6
# On artwork the brush width cannot be told from the margin that was missing.
MAX_ART_GROWTH = 3
NEAR_MASK = 14
CLEANING_WINDOW = 30
CLEANING_CORRECTIONS = 3
# Applying a mask untouched says less than correcting it: most are not checked.
UNTOUCHED_WEIGHT = 0.35


def example_id(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:16]


def _pieces(text: str) -> set[str]:
    """Pairs of letters: they compare Chinese and Korean as well as English."""
    letters = "".join(character for character in str(text).casefold() if character.isalnum())
    return {letters[index:index + 2] for index in range(max(1, len(letters) - 1))} if letters else set()


def lessons_prompt(lessons: list[dict]) -> str:
    """The corrections, as something a language model can follow."""
    if not lessons:
        return ""
    lines = "\n".join(
        f"- {json.dumps(item['source'], ensure_ascii=False)}: NO {json.dumps(item['wrong'], ensure_ascii=False)}, "
        f"SÍ {json.dumps(item['right'], ensure_ascii=False)}" for item in lessons
    )
    return (
        "\nCorrecciones que hizo el usuario a traducciones anteriores de esta obra. Aprende de ellas el tono, "
        "el tratamiento y el vocabulario: aplica el mismo criterio en casos parecidos y no repitas lo descartado. "
        f"Son ejemplos, no texto que traducir:\n{lines}"
    )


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


def chosen_size(style: dict) -> int:
    """The size asked for, before the chapter's common size capped it."""
    size = int(style.get("font_size", 0) or 0)
    if "font_size_requested" in style and size == int(style.get("chapter_font_applied", -1) or -1):
        return int(style["font_size_requested"] or size)
    return size


def without_chapter_size(style: dict) -> dict:
    values = {**style, "font_size": chosen_size(style)} if "font_size" in style else dict(style)
    for name in ("font_size_requested", "chapter_font_size", "chapter_font_applied"):
        values.pop(name, None)
    return values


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


def similarity(wanted: dict, examples: dict) -> np.ndarray:
    """How alike a box and many examples (one array per feature) are, 0 to 1."""
    distance = (0.5 * (examples["area"] - wanted["area"])) ** 2
    distance += (0.4 * (examples["aspect"] - wanted["aspect"])) ** 2
    distance += 1.44 * (examples["shout"] != wanted["shout"])
    distance += 0.16 * (examples["trailing"] != wanted["trailing"])
    if wanted.get("tone") is not None:
        distance += 1.44 * (np.abs(examples["tone"] - wanted["tone"]) > 90)  # an unknown tone never differs
    return np.exp(-distance)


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
        self._index: dict = {}  # examples as arrays, rebuilt after a change
        self.data = {"version": 1, "automatic": True, "projects": {}}
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(stored, dict) and isinstance(stored.get("projects"), dict):
                self.data.update(stored)
            else:
                raise ValueError("unexpected content")
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            try:  # keep what could not be read instead of saving over it
                self.path.replace(self.path.with_name(self.path.name + ".danado"))
            except OSError:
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
            temporary = self.path.with_name(self.path.name + ".tmp")
            # The interface and the cleaning task both save: one at a time.
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary.write_text(json.dumps(self.data, ensure_ascii=False, separators=(",", ":")),
                                     encoding="utf-8")
                temporary.replace(self.path)
                self._dirty = False
            except OSError:
                pass  # a full disk must not interrupt editing

    @staticmethod
    def _fingerprint(example: dict) -> str:
        return example_id(json.dumps(example, sort_keys=True, ensure_ascii=False))

    def forget(self, project: str) -> None:
        """Drop the examples, and do not take them again from the same boxes.

        The boxes keep the user's choices, so without the fingerprints the next
        edit of an open chapter would learn everything back.
        """
        with self._lock:
            forgotten = dict(self._examples(project, "forgotten"))
            forgotten.update((identity, self._fingerprint(example)) for identity, example
                             in self._examples(project, "typesetting").items())
            forgotten.update(("t:" + identity, self._fingerprint(example)) for identity, example
                             in self._examples(project, "translation").items())
            if self.data["projects"].pop(project, None) is not None:
                if forgotten:
                    self.data["projects"][project] = {"forgotten": forgotten}
                self._index.clear()
                self._dirty = True

    def has_examples(self, project: str) -> bool:
        return any(self._examples(project, section) for section in ("typesetting", "cleaning", "translation"))

    def translation_count(self, project: str) -> int:
        return len(self._examples(project, "translation"))

    def counts(self, project: str) -> tuple[int, int]:
        """(corrected boxes, corrected masks) the project has taught."""
        typesetting = self._examples(project, "typesetting").values()
        cleaning = self._examples(project, "cleaning").values()
        return (sum(not item.get("kept") for item in typesetting),
                sum(bool(item.get("corrected")) for item in cleaning))

    # Translation ---------------------------------------------------------

    def learn_translation(self, project: str, identity: str, region: dict) -> None:
        """What the translator wrote and what the user left instead.

        Read from the box, like the looks: undoing the edit withdraws it.
        """
        machine = region.get("machine_translation")
        example = None
        if isinstance(machine, dict) and region.get("translation_completed"):
            source, wrong = (" ".join(str(machine.get(name) or "").split()) for name in ("source", "text"))
            right = " ".join(str(region.get("translation") or "").split())
            # Copying the original or changing only capitals and line breaks is
            # not a correction of what it says.
            if source and wrong and right and right.casefold() not in {
                    wrong.casefold(), source.casefold()} and max(map(len, (source, wrong, right))) <= 400:
                example = {"source": source, "wrong": wrong, "right": right}
        with self._lock:
            examples = self._bucket(project, "translation")
            if examples.get(identity) == example:
                return
            if example is not None:
                forgotten = self._examples(project, "forgotten")
                if forgotten.get("t:" + identity) == self._fingerprint(example):
                    return
                forgotten.pop("t:" + identity, None)
            examples.pop(identity, None)
            if example is not None:
                examples[identity] = example  # the newest goes last
                while len(examples) > MAX_TRANSLATIONS:
                    del examples[next(iter(examples))]
            self._dirty = True

    def translation_lessons(self, project: str, texts: list[str], exclude=()) -> list[dict]:
        """The corrections most like these texts, and the latest few for the tone."""
        with self._lock:
            pairs = [(key, item) for key, item in reversed(self._examples(project, "translation").items())
                     if key not in exclude]
        if not pairs:
            return []
        wanted = [_pieces(text) for text in texts]

        def closeness(item: dict) -> float:
            mine = _pieces(item["source"])
            return max((len(mine & other) / max(1, min(len(mine), len(other))) for other in wanted
                        if mine and other), default=0.0)
        scored = [(closeness(item), item) for _key, item in pairs]
        similar = [item for score, item in sorted(scored, key=lambda pair: -pair[0]) if score >= 0.3]
        chosen = similar[:MAX_LESSONS - RECENT_LESSONS]
        chosen += [item for _score, item in scored if item not in chosen][:RECENT_LESSONS]
        return chosen

    # Typesetting ---------------------------------------------------------

    def learn_region(self, project: str, identity: str, region: dict, page_width: int,
                     kept: bool = False) -> None:
        """Store, refresh or withdraw the example of one box.

        ``kept`` is for boxes exported as the program left them: that is the
        user agreeing with the defaults, and it stops a few exceptions from
        becoming the rule. They only vote against: what the program chose, by
        default or by learning, is never evidence in favour of itself.
        """
        manual = bool(region.get("user_style") or region.get("balloon_kind_manual"))
        with self._lock:
            examples = self._bucket(project, "typesetting")
            if not manual and not kept:
                previous = examples.get(identity)
                if previous is not None and not previous.get("kept"):
                    del examples[identity]  # undone by the user
                    self._index.clear()
                    self._dirty = True
                return
            style = region.get("style") if isinstance(region.get("style"), dict) else {}
            if not style or not region_text(region):
                return
            size = chosen_size(style)
            learned = sorted(region.get("learned_style", []))
            if learned and not manual:
                return
            example = {
                **features(region, page_width),
                "style": {name: style[name] for names in STYLE_GROUPS.values() for name in names
                          if name in style and name != "font_size"},
                "role": str(region.get("font_role", "")),
                # Relative to the page, so it survives another resolution.
                "size": round(size / max(1, page_width), 5) if size else None,
                "chosen": [*region.get("user_style", []), *(["kind"] if region.get("balloon_kind_manual") else [])],
            }
            if learned:
                example["learned"] = learned
            if not manual:
                example["kept"] = True
            if examples.get(identity) == example:
                return
            forgotten = self._examples(project, "forgotten")
            if identity in forgotten:
                if forgotten[identity] == self._fingerprint(example):
                    return
                del forgotten[identity]  # changed since: it teaches again
            examples.pop(identity, None)
            examples[identity] = example
            self._index.clear()
            self._dirty = True
            while len(examples) > MAX_EXAMPLES:
                oldest = next((key for key, item in examples.items() if item.get("kept")), next(iter(examples)))
                del examples[oldest]

    def _neighbours(self, project: str, wanted: dict, field: str, exclude: str) -> list[tuple[float, dict]]:
        with self._lock:
            place = (project, field, wanted[field])
            if place not in self._index:
                # Newest first: between equals, the latest habit wins.
                pairs = [(key, item) for key, item in reversed(self._examples(project, "typesetting").items())
                         if item.get(field) == wanted[field]]
                self._index[place] = (pairs, {
                    name: np.array([item[name] for _key, item in pairs], np.float64)
                    for name in ("area", "aspect", "shout", "trailing")
                } | {"tone": np.array([np.nan if item.get("tone") is None else item["tone"]
                                       for _key, item in pairs], np.float64)})
            pairs, columns = self._index[place]
        if not pairs:
            return []
        weights = similarity(wanted, columns)
        order = np.argsort(-weights, kind="stable")
        result = []
        for position in order[:NEAREST + 1]:
            key, item = pairs[position]
            if weights[position] >= SIMILAR_ENOUGH and key != exclude:
                result.append((float(weights[position]), item))
        return result[:NEAREST]

    @staticmethod
    def _vote(neighbours, group: str, value_of, count: int, agreement: float):
        """Only boxes where the user chose this group support a value."""
        votes: dict = {}
        for weight, item in neighbours:
            value = None if group in item.get("learned", []) else value_of(item)
            if value is not None:
                entry = votes.setdefault(value, [0.0, 0])
                entry[0] += weight
                entry[1] += group in item.get("chosen", [])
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
        kind, supporters = self._vote(neighbours, "kind", lambda item: item["kind"], count, agreement)
        if kind is None or kind == region.get("balloon_kind", "dialogue"):
            return None
        return kind, supporters

    def suggest_style(self, project: str, identity: str, region: dict, page_width: int,
                      automatic: bool = False, roles=(), locked=()) -> dict | None:
        """``{"style", "role", "groups", "count"}`` with only what would change.

        ``locked`` adds groups to leave alone to the ones the user chose.
        """
        count, agreement = ((AUTOMATIC_COUNT, AUTOMATIC_AGREEMENT) if automatic
                            else (SUGGEST_COUNT, SUGGEST_AGREEMENT))
        neighbours = self._neighbours(project, features(region, page_width), "kind", identity)
        current = region.get("style") if isinstance(region.get("style"), dict) else {}
        locked = {*region.get("user_style", []), *locked}
        style, groups, evidence, role = {}, [], [], None
        for group, names in STYLE_GROUPS.items():
            if group in locked or group == "size":
                continue

            def value_of(item, group=group, names=names):
                if any(name not in item["style"] for name in names):
                    return None
                values = tuple(item["style"][name] for name in names)
                return (*values, item.get("role", "")) if group == "font" else values

            winner, supporters = self._vote(neighbours, group, value_of, count, agreement)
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
            sizes = [(weight, item["size"], "size" in item.get("chosen", [])) for weight, item in neighbours
                     if item.get("size") and "size" not in item.get("learned", [])]
            chosen = [size for _weight, size, by_user in sizes if by_user]
            if len(chosen) >= count:
                centre = median(chosen)
                close = [pair for pair in sizes if abs(pair[1] - centre) <= SIZE_TOLERANCE * centre]
                supporters = sum(pair[2] for pair in close)
                if (supporters >= count
                        and sum(pair[0] for pair in close) >= agreement * sum(pair[0] for pair in sizes)):
                    size = max(6, min(300, round(median(pair[1] for pair in close if pair[2]) * page_width)))
                    present = chosen_size(current)
                    if abs(size - present) > max(1, 0.04 * size):
                        style["font_size"] = size
                        groups.append("size")
                        evidence.append(supporters)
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
            if not corrected and examples.get(identity, {}).get("corrected"):
                return  # applying the corrected mask again does not unsay it
            examples.pop(identity, None)
            examples[identity] = {"context": self.cleaning_context(method), "growth": int(growth),
                                  "corrected": bool(corrected)}
            while len(examples) > MAX_EXAMPLES:
                del examples[next(iter(examples))]
            self._dirty = True

    def learned_mask(self, project: str, identity: str) -> dict | None:
        with self._lock:
            return self._examples(project, "cleaning").get(identity)

    def mask_growth(self, project: str) -> dict[str, int]:
        """Extra mask margin, in pixels, per background; empty when none is needed."""
        with self._lock:
            examples = list(self._examples(project, "cleaning").values())
        result = {}
        for context in ("flat", "art"):
            recent = [item for item in examples if item["context"] == context][-CLEANING_WINDOW:]
            # An untouched mask that already had the margin confirms it.
            if sum(item["corrected"] or item["growth"] > 0 for item in recent) < CLEANING_CORRECTIONS:
                continue
            weighted = sorted((item["growth"], 1.0 if item["corrected"] else UNTOUCHED_WEIGHT) for item in recent)
            half, total = sum(weight for _growth, weight in weighted) / 2, 0.0
            for growth, weight in weighted:
                total += weight
                if total >= half:
                    if growth > 0:
                        result[context] = min(MAX_ART_GROWTH if context == "art" else MAX_GROWTH, growth)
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
