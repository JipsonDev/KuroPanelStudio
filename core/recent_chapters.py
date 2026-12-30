"""The chapters opened last, for the start screen.

Only where each one is and a small picture of its first page are kept, in the
user's application data; nothing of the chapter itself is copied.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

LIMIT = 5
KINDS = ("folder", "files", "project")


def _file(root: Path) -> Path:
    return root / "recent.json"


def thumbs_dir(root: Path) -> Path:
    return root / "recent_thumbs"


def thumb_path(root: Path, path: str) -> Path:
    name = hashlib.sha1(str(path).casefold().encode("utf-8")).hexdigest()[:16]
    return thumbs_dir(root) / f"{name}.jpg"


def _same(left: str, right: str) -> bool:
    return str(left).casefold() == str(right).casefold()


def _read(root: Path) -> list[dict]:
    try:
        data = json.loads(_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = data.get("recent") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    return [
        entry for entry in entries
        if isinstance(entry, dict) and entry.get("kind") in KINDS and isinstance(entry.get("path"), str)
    ]


def _write(root: Path, entries: list[dict]) -> None:
    try:
        root.mkdir(parents=True, exist_ok=True)
        target = _file(root)
        draft = target.with_suffix(".tmp")
        draft.write_text(json.dumps({"recent": entries}, ensure_ascii=False, indent=1), encoding="utf-8")
        draft.replace(target)
    except OSError:
        return  # the start screen is a convenience: opening must never fail for it
    kept = {thumb_path(root, entry["path"]).name for entry in entries}
    try:
        for picture in thumbs_dir(root).glob("*.jpg"):
            if picture.name not in kept:
                picture.unlink(missing_ok=True)
    except OSError:
        pass


def _still_there(entry: dict) -> bool:
    path = Path(entry["path"])
    try:
        if entry["kind"] == "folder":
            return path.is_dir()
        if entry["kind"] == "files":
            return any(Path(name).is_file() for name in entry.get("files", []))
        return path.is_file()
    except OSError:
        return False


def load(root: Path) -> list[dict]:
    """What can still be opened, newest first; what was moved or deleted leaves the list."""
    entries = _read(root)
    alive = [entry for entry in entries if _still_there(entry)][:LIMIT]
    if len(alive) != len(entries):
        _write(root, alive)
    return alive


def remember(
    root: Path, kind: str, path: Path | str, title: str, pages: int,
    files: list[Path | str] | None = None, replaces: Path | str | None = None,
) -> None:
    """Put a chapter first. ``replaces`` is the folder a saved project came from."""
    if kind not in KINDS:
        return
    entry = {
        "kind": kind, "path": str(path), "title": str(title), "pages": int(pages),
        "opened": time.time(),
    }
    if kind == "files":
        entry["files"] = [str(name) for name in files or []]
    gone = [str(path)] + ([str(replaces)] if replaces is not None else [])
    entries = [
        old for old in _read(root)
        if not any(_same(old["path"], name) for name in gone) or (
            # Loose files of a folder are another entry than the whole folder.
            _same(old["path"], str(path)) and old["kind"] != kind and replaces is None
            and "project" not in (old["kind"], kind)
        )
    ]
    _write(root, [entry, *entries][:LIMIT])


def forget(root: Path, entry: dict) -> None:
    _write(root, [
        old for old in _read(root)
        if not (_same(old["path"], entry.get("path", "")) and old["kind"] == entry.get("kind"))
    ])


def when(opened: float, now: float | None = None) -> str:
    """«Hoy», «Ayer», «Hace 3 días» or the date."""
    now = time.time() if now is None else now
    today = time.localtime(now)
    then = time.localtime(opened)
    days = (time.mktime((today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1))
            - time.mktime((then.tm_year, then.tm_mon, then.tm_mday, 0, 0, 0, 0, 0, -1))) / 86400
    days = int(round(days))
    if days <= 0:
        return "Hoy"
    if days == 1:
        return "Ayer"
    if days < 30:
        return f"Hace {days} días"
    return time.strftime("%d/%m/%Y", then)
