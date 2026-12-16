import zipfile
from pathlib import Path

import pytest

from core.context_sources import (add_source_file, add_source_text, list_sources, reference_limit,
                                  reference_text, remove_source)
from core.font_profile_manager import FontProfileManager
from core.translation_manager import TranslationManager


@pytest.fixture
def manager(tmp_path):
    manager = FontProfileManager(tmp_path / "profiles")
    manager.create_type("Manhua")
    manager.create_project("Manhua", "Obra")
    return manager


def _docx(path: Path, paragraphs: list[str]) -> Path:
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return path


def test_notebook_export_and_gem_text_become_the_reference(manager, tmp_path):
    exported = _docx(tmp_path / "Cuaderno.docx", ["Lin Feng es el protagonista.", "Xiao Ling lo tutea."])
    add_source_file(manager, "Manhua", "Obra", exported)
    add_source_text(manager, "Manhua", "Obra", "Instrucciones del Gem", "Traduce con tono épico.")
    names = [source.name for source in list_sources(manager, "Manhua", "Obra")]
    assert names == ["Cuaderno.docx", "Instrucciones del Gem.txt"]
    text = reference_text(manager, "Manhua", "Obra")
    assert "Lin Feng es el protagonista.\nXiao Ling lo tutea." in text
    assert "=== Instrucciones del Gem.txt ===\nTraduce con tono épico." in text
    remove_source(manager, "Manhua", "Obra", "Cuaderno.docx")
    assert "Lin Feng" not in reference_text(manager, "Manhua", "Obra")


def test_reference_is_cut_and_bad_files_are_refused(manager, tmp_path):
    add_source_text(manager, "Manhua", "Obra", "Larga", "x" * 500)
    assert len(reference_text(manager, "Manhua", "Obra", limit=100)) < 200
    with pytest.raises(ValueError):
        add_source_file(manager, "Manhua", "Obra", tmp_path.joinpath("x.pdf"))
    with pytest.raises(ValueError):
        remove_source(manager, "Manhua", "Obra", "../profile.json")
    assert reference_limit("Gemini") > reference_limit("DeepSeek")
    assert reference_text(manager, "Manhua", "Otra") == ""


def test_reference_goes_in_the_stable_part_of_the_prompt():
    prompt = TranslationManager._prompt(["你好"], "ZH", "ES", [], "Tono serio.", "a → b", "Lin Feng: protagonista")
    assert prompt.index("Tono serio.") < prompt.index("Lin Feng: protagonista") < prompt.index("a → b")
    assert "FUENTES" not in TranslationManager._prompt(["你好"], "ZH", "ES", [], "", "", "")


def test_reference_reaches_gemini_and_changes_the_cache(monkeypatch):
    manager = TranslationManager()
    sent = []

    def fake_request(url, payload, headers, overrides):
        sent.append(payload["contents"][0]["parts"][0]["text"])
        return {"candidates": [{"content": {"parts": [{"text": '{"translations":["Hola"],"terms":[]}'}]}}]}

    monkeypatch.setattr(manager, "_request_with_thinking", fake_request)
    args = (["你好"], "Gemini", "gemini-2.5-flash", "key", "ZH", "ES", [], "", "")
    manager.translate_with_context(*args, reference="Fuente A")
    manager.translate_with_context(*args, reference="Fuente A")
    manager.translate_with_context(*args, reference="Fuente B")
    assert len(sent) == 2 and "Fuente A" in sent[0] and "Fuente B" in sent[1]
