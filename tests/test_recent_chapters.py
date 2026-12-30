"""The start screen offers the chapters opened last."""
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from core import recent_chapters
from test_direct_repairs import wait_for
from test_open_chapter import empty_window  # noqa: F401 - fixture


def chapter(root: Path, name: str, pages: int = 2) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    for index in range(pages):
        Image.new("RGB", (80, 120), (200, 30 * index, 90)).save(folder / f"{index + 1}.png")
    return folder


def test_newest_first_without_repeats_and_only_five(tmp_path):
    root = tmp_path / "data"
    folders = [chapter(tmp_path, f"cap{index}") for index in range(7)]
    for folder in folders:
        recent_chapters.remember(root, "folder", folder, folder.name, 2)
    recent_chapters.remember(root, "folder", folders[3], folders[3].name, 2)
    titles = [entry["title"] for entry in recent_chapters.load(root)]
    assert titles == ["cap3", "cap6", "cap5", "cap4", "cap2"]


def test_a_chapter_that_was_moved_leaves_the_list(tmp_path):
    root = tmp_path / "data"
    here, gone = chapter(tmp_path, "sigue"), chapter(tmp_path, "movido")
    recent_chapters.remember(root, "folder", here, "sigue", 2)
    recent_chapters.remember(root, "folder", gone, "movido", 2)
    for image in gone.iterdir():
        image.unlink()
    gone.rmdir()
    assert [entry["title"] for entry in recent_chapters.load(root)] == ["sigue"]
    assert [entry["title"] for entry in recent_chapters._read(root)] == ["sigue"]


def test_saving_the_project_takes_the_place_of_its_folder(tmp_path):
    root = tmp_path / "data"
    folder = chapter(tmp_path, "cap")
    project = tmp_path / "cap.mseproj"
    project.write_bytes(b"x")
    recent_chapters.remember(root, "folder", folder, "cap", 2)
    recent_chapters.remember(root, "project", project, "cap", 2, replaces=folder)
    assert [(entry["kind"], entry["title"]) for entry in recent_chapters.load(root)] == [("project", "cap")]


def test_a_broken_file_is_an_empty_list(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    (root / "recent.json").write_text("{nope", encoding="utf-8")
    assert recent_chapters.load(root) == []
    recent_chapters.remember(root, "folder", chapter(tmp_path, "cap"), "cap", 2)
    assert len(recent_chapters.load(root)) == 1


def test_when_reads_like_a_person_would_say_it():
    now = 1_800_000_000.0
    assert recent_chapters.when(now, now) == "Hoy"
    assert recent_chapters.when(now - 5 * 86400, now) == "Hace 5 días"
    assert "/" in recent_chapters.when(now - 90 * 86400, now)


def test_an_opened_chapter_shows_on_the_start_screen_and_opens_again(empty_window, tmp_path):
    window = empty_window
    welcome = window.canvas_shell.welcome
    assert welcome.recent.isHidden() and not welcome.cards
    folder = chapter(tmp_path, "capitulo 12", pages=3)
    window.load_chapter_folder(folder)
    wait_for(lambda: len(window.project.pages) == 3 and window.task_progress._owner is None)
    wait_for(lambda: recent_chapters.thumb_path(window.app_data, str(folder)).is_file())
    window.project.pages = []
    window._set_page(0)
    window._refresh_recent()
    wait_for(lambda: len(welcome.cards) == 1)
    card = welcome.cards[0]
    assert not welcome.recent.isHidden()
    assert card.entry["title"] == "capitulo 12" and card.detail == "3 páginas" and card.moment == "Hoy"
    assert card._picture is not None
    QTest.mouseClick(card, Qt.LeftButton)
    wait_for(lambda: len(window.project.pages) == 3)


def test_a_recent_can_be_taken_off_the_list(empty_window, tmp_path):
    window = empty_window
    welcome = window.canvas_shell.welcome
    for name in ("uno", "dos"):
        recent_chapters.remember(window.app_data, "folder", chapter(tmp_path, name), name, 2)
    window._refresh_recent()
    assert [card.entry["title"] for card in welcome.cards] == ["dos", "uno"]
    welcome.cards[0].remove.click()
    assert [card.entry["title"] for card in welcome.cards] == ["uno"]
    QTest.keyClick(welcome.cards[0], Qt.Key_Delete)
    assert not welcome.cards and welcome.recent.isHidden()
    assert recent_chapters.load(window.app_data) == []
