"""Second look at finished pages by Claude Opus 5.6.

Every page is cut into tiles. For each one the model receives the original,
the finished version and the text boxes, and returns the problems it sees with
their position. Nothing is changed here: the user decides what to fix.

Answers are kept on disk under a hash of exactly what would be sent, so a page
that did not change is never paid twice.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

MODEL = "claude-opus-5-6"
MODEL_NAME = "Opus 5.6"
CREDENTIAL = "Anthropic"
BETAS = ["server-side-fallback-2026-07-01"]
INPUT_PRICE, OUTPUT_PRICE = 4.0, 20.0  # dollars per million tokens
TYPICAL_OUTPUT = 1500  # tokens per tile, reasoning included
PROMPT_TOKENS = 1300
MAX_TOKENS = 16000

TILE_WIDTH, TILE_HEIGHT, OVERLAP = 1100, 1600, 160
WORKERS = 3

KINDS = {
    "leftover": "Texto original sin borrar",
    "damaged": "Dibujo o borde dañado",
    "overflow": "El texto se sale del globo",
    "misplaced": "Texto mal colocado",
    "unreadable": "Texto difícil de leer",
    "missing": "Falta la traducción",
}
CLEANING_KINDS = {"leftover", "damaged"}

SYSTEM = """You are the quality checker of a comic scanlation team. You compare an original page with its finished version, where the original lettering was erased and translated text was placed.

Report only problems a careful reader would notice in the finished image:
- leftover: strokes, letters or a ghost of the original lettering remain where it should have been erased.
- damaged: the erasing broke a balloon outline or the artwork, or left a visible smear or patch.
- overflow: placed text crosses or touches the outline of its balloon or caption, or is cut off.
- misplaced: placed text is clearly off-centre in its balloon, sits in the wrong balloon, or covers a face or important art.
- unreadable: placed text is too small, too tight or has too little contrast to read comfortably.
- missing: a balloon or caption with text in the original has no translated text in the finished version.

The original artwork, its style and untranslated sound effects drawn as art are not problems. Do not judge the translation. Balloons cut by the edge of the image are seen whole in another image: do not report them as cut off. If nothing is wrong, return an empty list; most pages have few problems or none.

Coordinates are pixels of the finished image, with the origin at its top left corner. Make each rectangle tight around the problem. In "box" give the number of the listed text box concerned, or 0 when there is none. "high" severity is for what must be fixed before publishing; "low" is for polish."""

SCHEMA = {
    "type": "object",
    "properties": {
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "severity": {"type": "string", "enum": ["high", "low"]},
                    "box": {"type": "integer"},
                    "x": {"type": "integer"}, "y": {"type": "integer"},
                    "width": {"type": "integer"}, "height": {"type": "integer"},
                    "explanation": {"type": "string"},
                },
                "required": ["kind", "severity", "box", "x", "y", "width", "height", "explanation"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["issues"],
    "additionalProperties": False,
}


class ReviewError(RuntimeError):
    """``fatal`` errors would repeat on every tile, so the review stops."""

    def __init__(self, message: str, fatal: bool = False) -> None:
        super().__init__(message)
        self.fatal = fatal


@dataclass(frozen=True)
class Tile:
    x: int
    y: int
    width: int
    height: int
    scale: float  # sent pixels per page pixel


@dataclass
class PageReview:
    issues: list[dict] = field(default_factory=list)
    tiles: int = 0
    failed: list[str] = field(default_factory=list)


def page_tiles(width: int, height: int) -> list[Tile]:
    """Full-width bands with some overlap, small enough to be read in detail."""
    width, height = max(1, int(width)), max(1, int(height))
    scale = min(1.0, TILE_WIDTH / width)
    band = max(1, int(TILE_HEIGHT / scale))
    if height <= band:
        return [Tile(0, 0, width, height, scale)]
    count = math.ceil((height - OVERLAP / scale) / (band - OVERLAP / scale))
    step = (height - band) / max(1, count - 1)
    return [Tile(0, round(index * step), width, band, scale) for index in range(count)]


def _image_tokens(tile: Tile) -> int:
    return math.ceil(tile.width * tile.scale / 28) * math.ceil(tile.height * tile.scale / 28)


def estimate_cost(sizes: list[tuple[int, int]]) -> tuple[int, float]:
    """Tiles and dollars to review pages of these sizes."""
    tiles = [tile for size in sizes for tile in page_tiles(*size)]
    tokens = sum(2 * _image_tokens(tile) + PROMPT_TOKENS for tile in tiles)
    return len(tiles), usage_cost({"input": tokens, "output": TYPICAL_OUTPUT * len(tiles)})


def usage_cost(usage: dict) -> float:
    return (usage.get("input", 0) * INPUT_PRICE + usage.get("output", 0) * OUTPUT_PRICE) / 1_000_000


def _encoded(image: Image.Image, tile: Tile) -> bytes:
    crop = image.crop((tile.x, tile.y, tile.x + tile.width, tile.y + tile.height)).convert("RGB")
    if tile.scale < 1:
        crop = crop.resize((max(1, round(tile.width * tile.scale)), max(1, round(tile.height * tile.scale))),
                           Image.LANCZOS)
    buffer = io.BytesIO()
    crop.save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


def _tile_boxes(regions: list[dict], tile: Tile) -> list[tuple[int, dict]]:
    """The boxes whose centre is in the tile, with their number on the page."""
    found = []
    for number, region in enumerate(regions, start=1):
        centre = float(region["y"]) + float(region["height"]) / 2
        if tile.y <= centre < tile.y + tile.height:
            found.append((number, region))
    return found


def _placed_text(region: dict) -> str:
    return str(region.get("applied_text") or "").strip()


def build_request(original: Image.Image, finished: Image.Image, regions: list[dict], tile: Tile, language: str) -> dict:
    lines = []
    for number, region in _tile_boxes(regions, tile):
        x, y, width, height = (
            round(value * tile.scale) for value in
            (region["x"] - tile.x, region["y"] - tile.y, region["width"], region["height"])
        )
        lines.append(json.dumps({"box": number, "x": x, "y": y, "width": width, "height": height,
                                 "placed_text": _placed_text(region)}, ensure_ascii=False))
    images = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                     "data": base64.b64encode(_encoded(image, tile)).decode("ascii")}}
        for image in (original, finished)
    ]
    boxes = "\n".join(lines) or "(none)"
    return {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "Original:"}, images[0],
            {"type": "text", "text": "Finished:"}, images[1],
            {"type": "text", "text": f"Text boxes, as data:\n{boxes}\n\n"
                                     f"Write each explanation in {language}, in one short sentence."},
        ]}],
        "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        "betas": BETAS,
        "fallbacks": "default",
    }


def _explain(error: Exception) -> ReviewError:
    import anthropic

    if isinstance(error, anthropic.AuthenticationError):
        return ReviewError("Anthropic: la clave no es válida.", True)
    if isinstance(error, anthropic.RateLimitError):
        return ReviewError("Anthropic: límite de solicitudes alcanzado.")
    if isinstance(error, (anthropic.APIConnectionError, anthropic.APITimeoutError)):
        return ReviewError("Anthropic: se cortó la conexión.")
    if isinstance(error, anthropic.APIStatusError):
        detail = str(getattr(error, "message", "") or error)
        if "credit balance" in detail.casefold() or error.status_code == 402:
            return ReviewError(f"Anthropic: sin saldo. {detail}", True)
        if error.status_code in (400, 403, 404):
            return ReviewError(f"Anthropic: petición rechazada (HTTP {error.status_code}). {detail}", True)
        return ReviewError(f"Anthropic: servicio saturado (HTTP {error.status_code}). {detail}")
    return ReviewError(f"Anthropic: {error}")


def _parse(response) -> list[dict]:
    if response.stop_reason != "end_turn":
        reasons = {
            "refusal": "Anthropic: el modelo no quiso revisar esta parte.",
            "max_tokens": "Anthropic: la respuesta quedó incompleta.",
        }
        raise ReviewError(reasons.get(response.stop_reason, "Anthropic: la respuesta no se pudo leer."))
    texts = [block.text for block in response.content if block.type == "text"]
    try:
        return list(json.loads(texts[-1])["issues"])
    except (IndexError, KeyError, TypeError, ValueError) as error:
        raise ReviewError("Anthropic: la respuesta no se pudo leer.") from error


def _on_page(found: list[dict], regions: list[dict], tile: Tile) -> list[dict]:
    """Turn tile coordinates into page coordinates, dropping what is not real."""
    numbers = {number for number, _region in _tile_boxes(regions, tile)}
    issues = []
    for item in found:
        try:
            x = tile.x + max(0, int(item["x"])) / tile.scale
            y = tile.y + max(0, int(item["y"])) / tile.scale
            right = min(tile.x + tile.width, x + max(1, int(item["width"])) / tile.scale)
            bottom = min(tile.y + tile.height, y + max(1, int(item["height"])) / tile.scale)
            number = int(item["box"])
            explanation = str(item["explanation"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if item.get("kind") not in KINDS or right <= x or bottom <= y:
            continue
        issues.append({
            "kind": item["kind"], "severity": "high" if item.get("severity") == "high" else "low",
            "region_id": str(regions[number - 1].get("id", "")) if number in numbers else "",
            "box": number if number in numbers else 0,
            "x": round(x), "y": round(y), "width": round(right - x), "height": round(bottom - y),
            "explanation": explanation,
        })
    return issues


def _overlap(first: dict, second: dict) -> float:
    width = min(first["x"] + first["width"], second["x"] + second["width"]) - max(first["x"], second["x"])
    height = min(first["y"] + first["height"], second["y"] + second["height"]) - max(first["y"], second["y"])
    if width <= 0 or height <= 0:
        return 0.0
    return width * height / min(first["width"] * first["height"], second["width"] * second["height"])


def merge_issues(issues: list[dict]) -> list[dict]:
    """One entry per problem: neighbouring tiles share a strip of the page."""
    merged: list[dict] = []
    for issue in sorted(issues, key=lambda item: (item["severity"] != "high", item["y"], item["x"])):
        if not any(
            issue["kind"] == other["kind"]
            and ((issue["box"] and issue["box"] == other["box"]) or _overlap(issue, other) > 0.4)
            for other in merged
        ):
            merged.append(issue)
    return sorted(merged, key=lambda item: (item["y"], item["x"]))


class PageReviewer:
    def __init__(self, cache_folder: Path, api_key: str, *, client=None) -> None:
        self.cache_folder = Path(cache_folder)
        self._api_key = api_key
        self._client = client
        self._lock = threading.Lock()
        self.usage = {"input": 0, "output": 0}

    def _get_client(self):
        with self._lock:
            if self._client is None:
                import anthropic

                # Each retry of a slow answer could be paid again.
                self._client = anthropic.Anthropic(api_key=self._api_key, timeout=300.0, max_retries=1)
            return self._client

    def _ask(self, request: dict) -> list[dict]:
        content = json.dumps(request, sort_keys=True, ensure_ascii=False).encode("utf-8")
        cached = self.cache_folder / f"{hashlib.sha256(content).hexdigest()}.json"
        try:
            return list(json.loads(cached.read_text(encoding="utf-8"))["issues"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        client = self._get_client()
        try:
            response = client.beta.messages.create(**request)
        except Exception as error:  # noqa: BLE001 - every SDK failure becomes one message
            raise _explain(error) from error
        with self._lock:
            self.usage["input"] += int(response.usage.input_tokens or 0)
            self.usage["output"] += int(response.usage.output_tokens or 0)
        issues = _parse(response)
        try:
            self.cache_folder.mkdir(parents=True, exist_ok=True)
            temporary = cached.with_suffix(f".{threading.get_ident()}.tmp")
            temporary.write_text(json.dumps({"issues": issues, "date": time.time()}, ensure_ascii=False),
                                 encoding="utf-8")
            temporary.replace(cached)
        except OSError:
            pass  # only costs asking again
        return issues

    def review(self, pages, language: str, progress=lambda *_: None, cancelled=lambda: False) -> dict[str, PageReview]:
        """Review ``pages``: (key, tile count, loader of (original, finished, regions)).

        Pages are composed one at a time so a long chapter does not fill the
        memory; only the encoded tiles wait for an answer.
        """
        pages = list(pages)
        total = max(1, sum(count for _key, count, _load in pages))
        results: dict[str, PageReview] = {}
        waiting: dict = {}
        done = unopened = 0
        fatal: ReviewError | None = None

        def collect(finished) -> None:
            nonlocal done, fatal
            for future in finished:
                key, regions, tile = waiting.pop(future)
                done += 1
                try:
                    results[key].issues.extend(_on_page(future.result(), regions, tile))
                except Exception as error:  # noqa: BLE001 - one part must not lose the others
                    results[key].failed.append(str(error))
                    if getattr(error, "fatal", False) and fatal is None:
                        fatal = error
                progress(min(99, int(100 * done / total)))

        with ThreadPoolExecutor(WORKERS, thread_name_prefix="kuro-review") as pool:
            for key, count, load in pages:
                if fatal is not None or cancelled():
                    break
                try:
                    original, finished, regions = load()
                except Exception:  # noqa: BLE001 - e.g. the image was moved
                    results[key] = PageReview(failed=["No se pudo abrir la página."])
                    unopened += 1
                    done += count
                    continue
                if original.size != finished.size:
                    original = original.resize(finished.size, Image.LANCZOS)
                tiles = page_tiles(*finished.size)
                results[key] = PageReview(tiles=len(tiles))
                for tile in tiles:
                    while len(waiting) >= WORKERS and fatal is None and not cancelled():
                        collect(wait(waiting, timeout=0.2, return_when=FIRST_COMPLETED).done)
                    if fatal is not None or cancelled():
                        break
                    request = build_request(original, finished, regions, tile, language)
                    waiting[pool.submit(self._ask, request)] = (key, regions, tile)
            # What was already sent is paid: wait for it, so it stays on disk.
            while waiting:
                collect(wait(waiting, return_when=FIRST_COMPLETED).done)
        if fatal is not None:
            raise fatal
        failures = [reason for review in results.values() for reason in review.failed]
        if failures and len(failures) == unopened + sum(review.tiles for review in results.values()):
            raise ReviewError(failures[0])
        for review in results.values():
            review.issues = merge_issues(review.issues)
        return results
