"""Reference documents of a series that every translation request reads.

A Gemini notebook (formerly NotebookLM) or a Gem keeps the knowledge of a
series in its sources and instructions, but neither offers a public API that a
desktop program could call with a Gemini API key. What both allow is taking
that knowledge out: notebook sources and notes export to Google Docs (and from
there to .docx, .txt or .md), and a Gem's instructions and knowledge files can
be copied. This module keeps those files in the translation project's
``context`` folder and turns them into one text that is sent, as the stable
part of the prompt, with every translation request of that project.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

SUPPORTED_SUFFIXES = (".txt", ".md", ".markdown", ".json", ".csv", ".tsv", ".docx", ".html", ".htm")
FOLDER_NAME = "context"

# Characters of reference sent with each request. Gemini reads a million
# tokens and bills a repeated prefix at its cached rate, so it gets far more
# room than providers with smaller windows.
REFERENCE_LIMITS = {"Gemini": 400_000, "OpenAI": 120_000, "DeepSeek": 60_000, "Alibaba Cloud": 60_000}
DEFAULT_REFERENCE_LIMIT = 40_000


@dataclass
class ContextSource:
    name: str
    path: Path
    characters: int


def sources_folder(manager, project_type: str, project: str) -> Path:
    return manager.project_path(project_type, project) / FOLDER_NAME


def _docx_text(path: Path) -> str:
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    lines = []
    for paragraph in root.iter(f"{namespace}p"):
        parts = []
        for node in paragraph.iter():
            if node.tag == f"{namespace}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{namespace}tab":
                parts.append("\t")
        lines.append("".join(parts))
    return "\n".join(lines)


def _html_text(value: str) -> str:
    value = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", value)
    value = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6])>", "\n", value)
    value = re.sub(r"(?i)</t[dh]>", "\t", value)
    return html.unescape(re.sub(r"<[^>]+>", "", value))


def read_source_text(path: Path) -> str:
    """Plain text of one reference file; raises ValueError when it can't be read."""
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"Formato no compatible: {path.name}. Usa {', '.join(SUPPORTED_SUFFIXES)}.")
    try:
        if suffix == ".docx":
            text = _docx_text(path)
        else:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            if suffix in {".html", ".htm"}:
                text = _html_text(text)
            elif suffix == ".json":
                try:
                    text = json.dumps(json.loads(text), ensure_ascii=False, indent=1)
                except json.JSONDecodeError:
                    pass
    except (OSError, KeyError, zipfile.BadZipFile, ElementTree.ParseError) as error:
        raise ValueError(f"No se pudo leer {path.name}: {error}") from error
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def list_sources(manager, project_type: str, project: str) -> list[ContextSource]:
    folder = sources_folder(manager, project_type, project)
    if not folder.is_dir():
        return []
    sources = []
    for path in sorted(folder.iterdir(), key=lambda item: item.name.casefold()):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        try:
            characters = len(read_source_text(path))
        except ValueError:
            characters = 0
        sources.append(ContextSource(path.name, path, characters))
    return sources


def _free_name(folder: Path, name: str) -> Path:
    candidate = folder / name
    stem, suffix, number = candidate.stem, candidate.suffix, 2
    while candidate.exists():
        candidate = folder / f"{stem} ({number}){suffix}"
        number += 1
    return candidate


def add_source_file(manager, project_type: str, project: str, source: Path) -> ContextSource:
    source = Path(source)
    text = read_source_text(source)  # refuse files that can't be read now, not at translation time
    if not text:
        raise ValueError(f"{source.name} no contiene texto.")
    folder = sources_folder(manager, project_type, project)
    folder.mkdir(parents=True, exist_ok=True)
    destination = _free_name(folder, source.name)
    shutil.copy2(source, destination)
    return ContextSource(destination.name, destination, len(text))


def add_source_text(manager, project_type: str, project: str, title: str, text: str) -> ContextSource:
    """Save pasted text (a Gem's instructions, a notebook note) as a reference file."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("No hay texto que guardar.")
    name = re.sub(r'[<>:"/\\|?*\n\r\t]+', "-", str(title or "").strip()).strip(" .") or "Notas"
    folder = sources_folder(manager, project_type, project)
    folder.mkdir(parents=True, exist_ok=True)
    destination = _free_name(folder, f"{name}.txt")
    destination.write_text(text + "\n", encoding="utf-8")
    return ContextSource(destination.name, destination, len(text))


def remove_source(manager, project_type: str, project: str, name: str) -> None:
    folder = sources_folder(manager, project_type, project).resolve()
    path = (folder / name).resolve()
    if path.parent != folder or not path.is_file():
        raise ValueError(f"No existe la fuente '{name}'.")
    path.unlink()


def reference_limit(provider: str) -> int:
    return REFERENCE_LIMITS.get(provider, DEFAULT_REFERENCE_LIMIT)


def reference_text(manager, project_type: str, project: str, limit: int = DEFAULT_REFERENCE_LIMIT) -> str:
    """All of a project's reference files as one text, cut at ``limit`` characters."""
    if not (project_type and project and manager.has_project(project_type, project)):
        return ""
    blocks = []
    for source in list_sources(manager, project_type, project):
        try:
            text = read_source_text(source.path)
        except ValueError:
            continue
        if text:
            blocks.append(f"=== {source.name} ===\n{text}")
    combined = "\n\n".join(blocks)
    if len(combined) > limit:
        combined = combined[:limit].rstrip() + "\n[… fuentes recortadas por longitud …]"
    return combined
