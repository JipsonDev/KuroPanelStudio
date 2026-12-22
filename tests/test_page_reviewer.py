"""The review sends each part once, maps answers to the page and explains failures."""
import json
import threading
from types import SimpleNamespace

import pytest
from PIL import Image

from core.failure_messages import describe_failure
from core.page_reviewer import (
    MODEL, TILE_HEIGHT, PageReviewer, ReviewError, estimate_cost, merge_issues, page_tiles,
)


def issue(**values):
    return {"kind": "leftover", "severity": "high", "box": 1, "x": 10, "y": 20, "width": 30, "height": 40,
            "explanation": "Quedan trazos.", **values}


class FakeClient:
    """Answers like the SDK and keeps what it was asked."""

    def __init__(self, answer):
        self.answer, self.requests, self.lock = answer, [], threading.Lock()
        self.beta = SimpleNamespace(messages=self)

    def create(self, **request):
        with self.lock:
            self.requests.append(request)
        result = self.answer(request)
        if isinstance(result, Exception):
            raise result
        stop, issues = result if isinstance(result, tuple) else ("end_turn", result)
        return SimpleNamespace(
            stop_reason=stop, usage=SimpleNamespace(input_tokens=1000, output_tokens=100),
            content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=json.dumps({"issues": issues}))],
        )


def page(key="p", size=(400, 600), regions=None, colour="white"):
    regions = [{"id": "a", "x": 5, "y": 10, "width": 60, "height": 60, "applied_text": "Hola"}] if regions is None else regions
    return key, len(page_tiles(*size)), lambda: (Image.new("RGB", size), Image.new("RGB", size, colour), regions)


def test_tiles_cover_long_pages_and_keep_their_detail():
    for size in ((800, 1000), (800, 12000), (2400, 3500), (1100, 1601)):
        tiles = page_tiles(*size)
        assert tiles[0].y == 0 and tiles[-1].y + tiles[-1].height == size[1]
        assert all(after.y < before.y + before.height for before, after in zip(tiles, tiles[1:]))
        assert all(round(tile.height * tile.scale) <= TILE_HEIGHT and tile.width == size[0] for tile in tiles)
    assert estimate_cost([(800, 12000)])[0] == len(page_tiles(800, 12000))


def test_unchanged_pages_are_not_paid_twice(tmp_path):
    client = FakeClient(lambda _request: [issue()])
    reviewer = PageReviewer(tmp_path, "k", client=client)
    first = reviewer.review([page()], "Spanish")
    assert first["p"].issues[0]["region_id"] == "a" and reviewer.usage == {"input": 1000, "output": 100}
    again = PageReviewer(tmp_path, "k", client=client)
    assert again.review([page()], "Spanish")["p"].issues == first["p"].issues
    assert len(client.requests) == 1 and again.usage == {"input": 0, "output": 0}
    again.review([page(colour="grey")], "Spanish")
    assert len(client.requests) == 2
    assert client.requests[0]["model"] == MODEL
    # The key and the page's name never travel inside the request.
    assert "k" not in client.requests[0] and "pagina" not in json.dumps(client.requests[0]["messages"])


def test_answers_become_page_coordinates(tmp_path):
    width, height = 2200, 6000
    last = page_tiles(width, height)[-1]
    regions = [{"id": "low", "x": 0, "y": 5700, "width": 100, "height": 100, "applied_text": "Fin"}]

    def answer(request):
        if '"placed_text": "Fin"' not in request["messages"][0]["content"][-1]["text"]:
            return []
        return [issue(x=100, y=200, width=50, height=50), issue(kind="nonsense"), issue(box=99, x=900, kind="overflow")]

    found = PageReviewer(tmp_path, "k", client=FakeClient(answer)).review(
        [page(size=(width, height), regions=regions)], "Spanish")["p"].issues
    assert [(item["x"], item["y"], item["width"], item["region_id"]) for item in found] == [
        (1800, last.y + 40, 60, ""), (200, last.y + 400, 100, "low")]


def test_neighbouring_parts_do_not_repeat_a_problem():
    same = [issue(region_id="", x=10, y=100), issue(region_id="", x=12, y=104, box=0), issue(kind="overflow")]
    assert len(merge_issues(same)) == 2


def test_a_part_that_fails_is_reported_and_not_remembered(tmp_path):
    answers = iter([("refusal", []), []])
    client = FakeClient(lambda _request: next(answers))
    result = PageReviewer(tmp_path, "k", client=client).review([page("a"), page("b", colour="grey")], "Spanish")
    assert sum(bool(review.failed) for review in result.values()) == 1
    assert len(list(tmp_path.glob("*.json"))) == 1
    with pytest.raises(ReviewError):
        PageReviewer(tmp_path / "x", "k", client=FakeClient(lambda _request: ("max_tokens", []))).review([page()], "Spanish")


def test_wrong_key_stops_at_once_with_a_clear_message(tmp_path):
    anthropic = pytest.importorskip("anthropic")
    response = SimpleNamespace(status_code=401, headers={}, request=None)
    error = anthropic.AuthenticationError("invalid x-api-key", response=response, body=None)
    client = FakeClient(lambda _request: error)
    pages = [page(str(number), colour=(number, 0, 0)) for number in range(20)]
    with pytest.raises(ReviewError) as caught:
        PageReviewer(tmp_path, "k", client=client).review(pages, "Spanish")
    assert len(client.requests) < 10
    assert describe_failure("Revisión", str(caught.value)).title == "Anthropic rechazó la clave"


def test_cancelling_stops_sending(tmp_path):
    client = FakeClient(lambda _request: [])
    PageReviewer(tmp_path, "k", client=client).review([page()], "Spanish", cancelled=lambda: True)
    assert client.requests == []


def test_a_page_that_cannot_be_opened_does_not_lose_the_others(tmp_path):
    def missing():
        raise FileNotFoundError("x.png")

    client = FakeClient(lambda _request: [issue()])
    result = PageReviewer(tmp_path, "k", client=client).review([("lost", 1, missing), page("ok")], "Spanish")
    assert result["lost"].failed and result["ok"].issues
    with pytest.raises(ReviewError):
        PageReviewer(tmp_path, "k", client=client).review([("lost", 1, missing)], "Spanish")
