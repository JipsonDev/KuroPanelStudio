"""Bounded undo/redo timeline for editor document snapshots."""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field


def copy_state(value):
    """Copy containers while sharing immutable NumPy patch buffers."""
    if isinstance(value, dict):
        return {key: copy_state(item) for key, item in value.items()}
    if isinstance(value, list):
        return [copy_state(item) for item in value]
    if isinstance(value, tuple):
        return tuple(copy_state(item) for item in value)
    if value is None or isinstance(value, (str, bytes, int, float)):
        return value  # immutable: deepcopy would only spend time
    if value.__class__.__module__.startswith("numpy"):
        return value
    return copy.deepcopy(value)


PAGE_SECTIONS = ("page_regions", "page_texts", "page_styles")


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _capture(snapshot: dict, previous: dict | None, previous_print: dict | None) -> tuple[dict, dict]:
    """Copy and fingerprint a snapshot, sharing the pages that did not change.

    Entries are never handed out without a copy, so two of them can hold the
    same page. Copying a whole chapter on every edit and page turn froze the
    window for longer than drawing the page.
    """
    entry = copy_state({name: value for name, value in snapshot.items() if name not in PAGE_SECTIONS})
    prints = {"rest": _fingerprint({
        name: value for name, value in snapshot.items() if name not in PAGE_SECTIONS
    })}
    for section in PAGE_SECTIONS:
        if section not in snapshot:
            continue
        old = (previous or {}).get(section, {})
        old_prints = (previous_print or {}).get(section, {})
        pages, page_prints = {}, {}
        for key, value in snapshot[section].items():
            try:
                same = key in old_prints and bool(old[key] == value)
            except ValueError:  # arrays do not compare to one answer
                same = False
            pages[key] = old[key] if same else copy_state(value)
            page_prints[key] = old_prints[key] if same else _dump(value)
        entry[section], prints[section] = pages, page_prints
    return entry, prints


def _fingerprint(snapshot: dict) -> str:
    """Compare document state without serialising the large pixel buffers."""
    clean = {}
    for page_key, result in snapshot.get("clean_results", {}).items():
        clean[page_key] = [
            {
                "id": patch.get("id"),
                "x": int(patch.get("x", 0)),
                "y": int(patch.get("y", 0)),
                "shape": list(getattr(patch.get("pixels"), "shape", ())),
            }
            for patch in result.get("patches", [])
        ]
    watermark = dict(snapshot.get("watermark_settings") or {})
    # Include watermark-only edits without serialising the PNG into every
    # history fingerprint. Otherwise dragging a mark never dirtied the
    # document, and undo/autosave could restore its previous position.
    watermark["png_bytes"] = hashlib.sha256(watermark.get("png_bytes", b"")).hexdigest()
    comparable = {
        "active_index": snapshot.get("active_index", 0),
        "page_regions": snapshot.get("page_regions", {}),
        "page_texts": snapshot.get("page_texts", {}),
        "page_styles": snapshot.get("page_styles", {}),
        "style_presets": snapshot.get("style_presets", {}),
        "clean_results": clean,
        "watermark_settings": watermark,
    }
    return json.dumps(comparable, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


@dataclass
class HistoryManager:
    """A post-action timeline; restoring an entry never creates another one."""

    limit: int = 80
    _entries: list[dict] = field(default_factory=list)
    _fingerprints: list[dict] = field(default_factory=list)
    _index: int = -1

    @property
    def can_undo(self) -> bool:
        return self._index > 0

    @property
    def can_redo(self) -> bool:
        return 0 <= self._index < len(self._entries) - 1

    @property
    def current(self) -> dict | None:
        """The present entry, to know later whether anything changed."""
        return self._current()[0]

    def reset(self, snapshot: dict) -> None:
        entry, fingerprint = _capture(snapshot, None, None)
        self._entries, self._fingerprints = [entry], [fingerprint]
        self._index = 0

    def record(self, snapshot: dict) -> bool:
        entry, fingerprint = _capture(snapshot, *self._current())
        if self._index >= 0 and self._fingerprints[self._index] == fingerprint:
            return False
        del self._entries[self._index + 1 :]
        del self._fingerprints[self._index + 1 :]
        self._entries.append(entry)
        self._fingerprints.append(fingerprint)
        if len(self._entries) > self.limit:
            overflow = len(self._entries) - self.limit
            del self._entries[:overflow]
            del self._fingerprints[:overflow]
        self._index = len(self._entries) - 1
        return True

    def replace_current(self, snapshot: dict) -> None:
        """Update non-undoable state such as the currently viewed page."""
        if self._index < 0:
            self.reset(snapshot)
            return
        self._entries[self._index], self._fingerprints[self._index] = _capture(snapshot, *self._current())

    def _current(self) -> tuple[dict | None, dict | None]:
        if self._index < 0:
            return None, None
        return self._entries[self._index], self._fingerprints[self._index]

    def undo(self) -> dict | None:
        if not self.can_undo:
            return None
        self._index -= 1
        return copy_state(self._entries[self._index])

    def redo(self) -> dict | None:
        if not self.can_redo:
            return None
        self._index += 1
        return copy_state(self._entries[self._index])
