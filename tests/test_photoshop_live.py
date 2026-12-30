"""A page sent to Photoshop comes back as it is edited there, without saving."""
import base64
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from core.photoshop_live import (
    LiveLink, Photoshop, PhotoshopBusy, PhotoshopError, PhotoshopGone, PowerShellHost, changed_patches,
    without_session,
)


def page(height=400, width=120):
    rng = np.random.default_rng(3)
    return rng.integers(0, 255, (height, width, 3), dtype=np.uint8)


def apply(base, patches):
    result = base.copy()
    for patch in patches:
        y, x = patch["y"], patch["x"]
        h, w = patch["mask"].shape
        area = result[y:y + h, x:x + w]
        area[patch["mask"] > 0] = patch["pixels"][patch["mask"] > 0]
    return result


def test_only_what_was_touched_comes_back_and_rebuilds_the_page():
    base = page()
    edited = base.copy()
    edited[10:30, 20:60] = 255
    edited[300:320, 5:15] = 0
    patches = changed_patches(base, edited, "s1")
    assert len(patches) == 2  # far apart: nothing in between is carried
    assert sum(patch["pixels"].shape[0] for patch in patches) <= 42
    assert np.array_equal(apply(base, patches), edited)
    assert all(patch["kind"] == "photoshop" and patch["session"] == "s1" for patch in patches)
    assert changed_patches(base, base.copy(), "s1") == []
    other = [{"session": "old"}, {"kind": "automatic"}]
    assert without_session([*other, *patches], "s1") == other


def test_a_shape_inside_its_rectangle_leaves_the_rest_alone():
    base = page()
    edited = base.copy()
    edited[50, 50] = (base[50, 50].astype(int) + 9) % 255
    edited[60, 70] = (base[60, 70].astype(int) + 9) % 255
    (patch,) = changed_patches(base, edited, "s")
    assert int(np.count_nonzero(patch["mask"])) == 2


def test_another_size_is_not_compared():
    with pytest.raises(ValueError):
        changed_patches(page(400), page(300), "s")


class FakePhotoshop:
    """Documents are arrays; an edit moves the history like Photoshop does."""

    def __init__(self):
        self.documents: dict[str, np.ndarray] = {}
        self.front = ""
        self.revision = 100
        self.copies = 0
        self.busy = False
        self.gone = False
        self.lock = threading.Lock()

    def open(self, image, flat):
        with self.lock:
            name = str(len(self.documents) + 1)
            self.documents[name] = np.asarray(Image.open(image).convert("RGB")).copy()
            self.front = name
            Image.fromarray(self.documents[name]).save(flat)
            return name, str(self.revision)

    def glance(self):
        return None

    def state(self):
        with self.lock:
            if self.gone:
                raise PhotoshopGone("closed")
            if self.busy:
                raise PhotoshopBusy("busy")
            return self.front, str(self.revision), set(self.documents)

    def flat_copy(self, document, flat):
        with self.lock:
            if document != self.front:
                return False
            self.copies += 1
            Image.fromarray(self.documents[document]).save(flat)
            return True

    def paint(self, document, box, value):
        with self.lock:
            x, y, w, h = box
            self.documents[document][y:y + h, x:x + w] = value
            self.revision += 1


@pytest.fixture
def linked(tmp_path):
    events = []
    photoshop = FakePhotoshop()
    link = LiveLink(photoshop, tmp_path, lambda kind, key, payload: events.append((kind, key, payload)))
    link.GLANCE, link.CERTAIN, link.QUIET = 0.01, 0.01, 0.03
    yield link, photoshop, events, tmp_path
    link.shutdown()


def until(check, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("no llegó a tiempo")


def kinds(events):
    return [kind for kind, _key, _payload in events]


def send(tmp_path, link, key="p1", session="s1"):
    base = page()
    source = tmp_path / f"{key}.png"
    Image.fromarray(base).save(source)
    link.follow(key, session, source)
    return base


def test_each_edit_arrives_without_saving_and_undo_takes_it_back(linked):
    link, photoshop, events, tmp_path = linked
    base = send(tmp_path, link)
    until(lambda: kinds(events) == ["opened"])
    photoshop.paint("1", (10, 20, 30, 15), 255)
    until(lambda: kinds(events).count("changed") == 1)
    session, patches = events[-1][2]
    assert session == "s1" and np.array_equal(apply(base, patches), photoshop.documents["1"])
    photoshop.paint("1", (40, 200, 20, 20), 0)
    until(lambda: kinds(events).count("changed") == 2)
    assert np.array_equal(apply(base, events[-1][2][1]), photoshop.documents["1"])
    # Undo in Photoshop: the page is the one that was sent again.
    with photoshop.lock:
        photoshop.documents["1"] = base.copy()
        photoshop.revision += 1
    until(lambda: kinds(events).count("changed") == 3)
    assert events[-1][2] == ("s1", [])


def test_strokes_in_a_row_wait_for_the_hand_to_stop(linked):
    link, photoshop, events, tmp_path = linked
    link.QUIET = 0.15
    send(tmp_path, link)
    until(lambda: kinds(events) == ["opened"])
    for step in range(5):
        photoshop.paint("1", (5 * step, 5 * step, 4, 4), 7)
        time.sleep(0.03)
    until(lambda: "changed" in kinds(events))
    time.sleep(0.2)
    assert kinds(events).count("changed") == 1 and photoshop.copies == 1


def test_another_tab_in_front_is_never_taken_for_the_page(linked):
    link, photoshop, events, tmp_path = linked
    send(tmp_path, link)
    until(lambda: kinds(events) == ["opened"])
    with photoshop.lock:
        photoshop.documents["9"] = page()
        photoshop.front = "9"
        photoshop.revision += 5
    time.sleep(0.15)
    assert kinds(events) == ["opened"] and photoshop.copies == 0


def test_busy_is_waited_and_closing_the_document_ends_it(linked):
    link, photoshop, events, tmp_path = linked
    send(tmp_path, link)
    until(lambda: kinds(events) == ["opened"])
    photoshop.busy = True
    photoshop.paint("1", (1, 1, 5, 5), 3)
    time.sleep(0.1)
    assert kinds(events) == ["opened"]
    photoshop.busy = False
    until(lambda: "changed" in kinds(events))
    with photoshop.lock:
        del photoshop.documents["1"]
        photoshop.front = ""
    until(lambda: events[-1] == ("ended", "p1", ("s1", "closed")))
    assert not list(tmp_path.glob("*.tif"))


def test_photoshop_closed_ends_every_page_without_asking_again(linked):
    link, photoshop, events, tmp_path = linked
    send(tmp_path, link)
    until(lambda: kinds(events) == ["opened"])
    photoshop.gone = True
    until(lambda: events[-1] == ("ended", "p1", ("s1", "closed")))


def test_a_page_that_cannot_open_says_why(tmp_path):
    events = []

    class Broken(FakePhotoshop):
        def open(self, image, flat):
            raise PhotoshopError("No encontré Photoshop instalado en este equipo.")

    link = LiveLink(Broken(), tmp_path, lambda *event: events.append(event))
    link.follow("p1", "s1", tmp_path / "x.png")
    until(lambda: bool(events))
    link.shutdown()
    assert events == [("failed", "p1", ("s1", "No encontré Photoshop instalado en este equipo."))]


def test_a_photoshop_that_is_starting_or_was_closed_is_tried_again(tmp_path):
    events = []

    class Slow(FakePhotoshop):
        answers = [PhotoshopBusy("arrancando"), PhotoshopGone("cerrado"), None]

        def open(self, image, flat):
            problem = self.answers.pop(0)
            if problem is not None:
                raise problem
            return super().open(image, flat)

    link = LiveLink(Slow(), tmp_path, lambda *event: events.append(event))
    send(tmp_path, link)
    until(lambda: bool(events), 8)
    link.shutdown()
    assert events[0] == ("opened", "p1", ("s1", ""))


def test_after_shutdown_nothing_more_is_told(tmp_path):
    events = []
    link = LiveLink(FakePhotoshop(), tmp_path, lambda *event: events.append(event))
    send(tmp_path, link)
    until(lambda: bool(events))
    link.shutdown()
    link._emit("changed", "p1", ("s1", []))
    assert kinds(events) == ["opened"]


def test_scripts_carry_paths_with_any_letter_and_read_the_answer(tmp_path):
    sent = []

    def run(code):
        sent.append(code)
        return "41|273" if "app.open" in code else ("41|274|41,52" if "ids.push" in code else "ok")

    photoshop = Photoshop(run)
    assert photoshop.open(Path("C:/Users/Ñandú/pág 1.png"), Path("C:/t/s.tif")) == ("41", "273")
    assert "\\u00d1and\\u00fa" in sent[0] and "DialogModes.NO" in sent[0] and "TIFFEncoding.NONE" in sent[0]
    assert photoshop.state() == ("41", "274", {"41", "52"})
    assert photoshop.flat_copy("41", Path("C:/t/s.tif")) is True
    assert "true,Extension.LOWERCASE" in sent[2]  # a copy: the document stays as it is
    assert Photoshop(lambda code: "||").state() == ("", "", set())


HOST = r'''
import base64, sys
for line in sys.stdin:
    line = line.strip()
    if line == "glance":
        text, kind = "7|3|Pincel", "ok"
    else:
        code = base64.b64decode(line).decode("utf-8")
        if code == "busy":
            text, kind = "8001010A|ocupado", "err"
        elif code == "gone":
            text, kind = "800706BA|sin servidor", "err"
        elif code == "none":
            text, kind = "80131500|KP_NO_PHOTOSHOP", "err"
        else:
            text, kind = "eco:" + code, "ok"
    print(kind + " " + base64.b64encode(text.encode("utf-8")).decode("ascii"), flush=True)
'''


def test_the_helper_speaks_in_lines_and_names_each_kind_of_error(tmp_path):
    script = tmp_path / "host.py"
    script.write_text(HOST, encoding="utf-8")
    host = PowerShellHost(tmp_path, [sys.executable, str(script)])
    try:
        assert host.run("página ñ") == "eco:página ñ"
        assert host.glance() == "7|3|Pincel"
        with pytest.raises(PhotoshopBusy):
            host.run("busy")
        with pytest.raises(PhotoshopGone):
            host.run("gone")
        with pytest.raises(PhotoshopError, match="No encontré Photoshop"):
            host.run("none")
        assert host.run("sigue") == "eco:sigue"
    finally:
        host.close()
    assert host._process is None


# --- In the window ------------------------------------------------------------

from test_direct_repairs import wait_for  # noqa: E402
from test_open_chapter import empty_window  # noqa: E402,F401 - fixture


@pytest.fixture
def following(empty_window, tmp_path):  # noqa: F811
    window = empty_window
    folder = tmp_path / "cap"
    folder.mkdir()
    Image.fromarray(page(300, 200)).save(folder / "1.png")
    Image.fromarray(page(300, 200)).save(folder / "2.png")
    photoshop = FakePhotoshop()
    window._connect_photoshop = lambda _folder: (photoshop, lambda: None)
    window.load_chapter_folder(folder)
    wait_for(lambda: window._displayed_page_path is not None and window.task_progress._owner is None)
    yield window, photoshop
    window._leave_photoshop_everywhere()


def test_the_button_sends_the_page_and_every_change_lands_on_it(following):
    window, photoshop = following
    shell = window.canvas_shell
    key = window._active_key()
    assert shell.photoshop_button.state() == "idle"
    window.open_in_photoshop()
    assert shell.photoshop_button.state() == "opening" and not shell.photoshop_button.isEnabled()
    wait_for(lambda: shell.photoshop_button.state() == "live")
    link = window._photoshop_link
    link.GLANCE, link.CERTAIN, link.QUIET = 0.01, 0.01, 0.03
    sent = photoshop.documents["1"].copy()
    assert sent.shape == (300, 200, 3)
    steps = len(window.history._entries)
    photoshop.paint("1", (20, 30, 40, 25), 255)
    wait_for(lambda: bool(window.clean_results.get(key, {}).get("patches")))
    patches = window.clean_results[key]["patches"]
    assert np.array_equal(apply(sent, patches), photoshop.documents["1"])
    assert all(patch["kind"] == "photoshop" for patch in patches)
    photoshop.paint("1", (100, 200, 30, 30), 0)
    wait_for(lambda: len(window.clean_results[key]["patches"]) == 2)
    wait_for(lambda: not window._photoshop_history.isActive(), 4000)
    assert len(window.history._entries) == steps + 1 and window._dirty
    # What is exported is what Photoshop shows.
    from core.export_manager import compose_page
    exported = np.asarray(compose_page(window.project.active_page, [], window.clean_results[key], {}).convert("RGB"))
    assert np.array_equal(exported, photoshop.documents["1"])


def test_other_pages_are_left_alone_and_letting_go_keeps_the_changes(following):
    window, photoshop = following
    shell = window.canvas_shell
    key = window._active_key()
    window.open_in_photoshop()
    wait_for(lambda: shell.photoshop_button.state() == "live")
    link = window._photoshop_link
    link.GLANCE, link.CERTAIN, link.QUIET = 0.01, 0.01, 0.03
    window.next_page()
    wait_for(lambda: window._active_key() != key and shell.photoshop_button.state() == "idle")
    photoshop.paint("1", (5, 5, 10, 10), 9)
    wait_for(lambda: bool(window.clean_results.get(key, {}).get("patches")))
    assert not window.clean_results.get(window._active_key(), {}).get("patches")
    window.previous_page()
    wait_for(lambda: window._active_key() == key and shell.photoshop_button.state() == "live")
    shell.photoshop_button.click()
    wait_for(lambda: shell.photoshop_button.state() == "idle")
    assert window.clean_results[key]["patches"] and key not in window._photoshop_pages


def test_without_photoshop_the_button_comes_back_and_says_why(empty_window, tmp_path):  # noqa: F811
    window = empty_window
    folder = tmp_path / "cap"
    folder.mkdir()
    Image.fromarray(page(100, 80)).save(folder / "1.png")

    class Missing(FakePhotoshop):
        def open(self, image, flat):
            raise PhotoshopError("No encontré Photoshop instalado en este equipo.")

    window._connect_photoshop = lambda _folder: (Missing(), lambda: None)
    window.load_chapter_folder(folder)
    wait_for(lambda: window._displayed_page_path is not None and window.task_progress._owner is None)
    window.open_in_photoshop()
    wait_for(lambda: window.canvas_shell.photoshop_button.state() == "idle" and not window._photoshop_pages)
    assert any("Photoshop" in getattr(toast, "message_key", ("",))[0] for toast in window._active_toasts)


def test_a_late_answer_for_a_page_let_go_of_changes_nothing(following):
    window, photoshop = following
    shell = window.canvas_shell
    key = window._active_key()
    window.open_in_photoshop()
    first = window._photoshop_pages[key]
    window.leave_photoshop()
    assert shell.photoshop_button.state() == "idle"
    window.open_in_photoshop()
    second = window._photoshop_pages[key]
    assert second != first
    window._photoshop_event("ended", key, (first, "closed"))
    window._photoshop_event("changed", key, (first, [{"x": 0, "y": 0, "session": first}]))
    assert window._photoshop_pages.get(key) == second and not window.clean_results.get(key, {}).get("patches")
    wait_for(lambda: shell.photoshop_button.state() == "live")


def test_what_is_painted_here_afterwards_stays_on_top_and_undo_keeps_its_step(following):
    window, photoshop = following
    key = window._active_key()
    window.open_in_photoshop()
    wait_for(lambda: window.canvas_shell.photoshop_button.state() == "live")
    link = window._photoshop_link
    link.GLANCE, link.CERTAIN, link.QUIET = 0.01, 0.01, 0.03
    photoshop.paint("1", (20, 30, 40, 25), 255)
    wait_for(lambda: bool(window.clean_results.get(key, {}).get("patches")))
    assert window._dirty
    mine = {"x": 0, "y": 0, "pixels": np.zeros((4, 4, 3), np.uint8), "mask": np.full((4, 4), 255, np.uint8),
            "kind": "manual", "id": "mine"}
    window.clean_results[key]["patches"].append(mine)
    photoshop.paint("1", (100, 200, 30, 30), 0)
    wait_for(lambda: len(window.clean_results[key]["patches"]) == 3)
    assert window.clean_results[key]["patches"][-1] is mine
    steps = len(window.history._entries)
    assert window._photoshop_history.isActive()
    window.undo()  # the pending step is written first, then undone
    assert not window._photoshop_history.isActive() and len(window.history._entries) >= steps
