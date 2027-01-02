"""Language-aware line breaking for translated comics."""
from __future__ import annotations

from functools import lru_cache
import re
import unicodedata
from typing import Callable


CJK_CLOSING = set(
    "、。，．！？：；％‰℃)]}〉》」』】〕〗〙〛…—～ー"
    "ぁぃぅぇぉゃゅょっゎァィゥェォャュョッヮヵヶ"
    "々〻ゝゞヽヾ〆〳〴〵・:;!?%”’»"
)
CJK_OPENING = set("([{〈《「『【〔〖〘〚（［｛“‘«¿¡")
HANGING_PUNCTUATION = set(",.;:!?…，。！？、；：)]}》」』】”’»")
SPANISH_VOWELS = "aeiouáéíóúüAEIOUÁÉÍÓÚÜ"


def detect_language(text: str, configured: str = "auto") -> str:
    selected = str(configured or "auto").lower()
    if selected in {"es", "zh", "ja", "ko"}:
        return selected
    value = str(text)
    if re.search(r"[\u3040-\u30ff]", value):
        return "ja"
    if re.search(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]", value):
        return "ko"
    if re.search(r"[\u3400-\u9fff\uf900-\ufaff]", value):
        return "zh"
    return "es"


@lru_cache(maxsize=2048)
def spanish_hyphen_points(word: str) -> tuple[int, ...]:
    """Return conservative syllable boundaries, preferring Pyphen if present."""
    clean = word.strip("¿¡.,;:!?…()[]{}\"'“”‘’")
    offset = word.find(clean)
    if len(clean) < 7:
        return ()
    try:
        import pyphen
        inserted = pyphen.Pyphen(lang="es_ES").inserted(clean)
        points, position = [], 0
        for piece in inserted.split("-")[:-1]:
            position += len(piece)
            points.append(offset + position)
        return tuple(point for point in points if 2 <= point <= len(word) - 3)
    except ImportError:
        pass
    points = []
    for index in range(2, len(clean) - 2):
        left, current = clean[index - 1], clean[index]
        if left in SPANISH_VOWELS and current not in SPANISH_VOWELS:
            # Keep common consonant clusters together.
            cluster = clean[index:index + 2].lower()
            if cluster not in {"ch", "ll", "rr", "br", "bl", "cr", "cl", "dr", "fr", "fl", "gr", "gl", "pr", "pl", "tr"}:
                points.append(offset + index)
    return tuple(points)


def _emergency_hyphen_points(word: str) -> range:
    """Fallback for long unrecognized words that cannot fit any legal split."""
    clean = str(word)
    if len(clean) < 9 or not clean.isalpha():
        return range(0)
    return range(3, len(clean) - 2)


def _visible_width(text: str, measure: Callable[[str], float], hanging: bool) -> float:
    width = float(measure(text))
    if hanging and text and text[-1] in HANGING_PUNCTUATION:
        width -= float(measure(text[-1])) * 0.42
    return max(0.0, width)


def _break_allowed_cjk(text: str, end: int) -> bool:
    if not 0 < end < len(text):
        return True
    previous, following = text[end - 1], text[end]
    if previous in CJK_OPENING or following in CJK_CLOSING:
        return False
    # UAX #14: a combining mark stays attached to its base character.
    if unicodedata.category(following).startswith("M"):
        return False
    return True


def _cjk_wrap(
    text: str, widths: list[float], measure: Callable[[str], float],
    orphan_control: bool, hanging: bool,
) -> list[str] | None:
    chars = [char for char in str(text) if not char.isspace()]
    count, total = len(widths), len(chars)
    joined = "".join(chars)
    allowed = [_break_allowed_cjk(joined, end) for end in range(total + 1)]
    # What is left can never fit in the lines that are left: say so before
    # trying every break (most of the time of a size that does not fit).
    single: dict[str, float] = {}
    rest = [0.0] * (total + 1)
    for index in range(total - 1, -1, -1):
        char = chars[index]
        if char not in single:
            single[char] = float(measure(char))
        rest[index] = rest[index + 1] + single[char]
    hung = max((single[char] for char in single if char in HANGING_PUNCTUATION), default=0.0) if hanging else 0.0
    room = [0.0] * (count + 1)
    for line in range(count - 1, -1, -1):
        room[line] = room[line + 1] + widths[line] + hung * 0.42
    slack = 1.0 + rest[0] * 0.03  # kerning lost or won at a cut
    spans: dict[tuple[int, int], float] = {}

    @lru_cache(maxsize=None)
    def solve(position: int, line: int):
        if position == total:
            return (0.0, ()) if line == count else None
        if line >= count or total - position < count - line:
            return None
        if rest[position] > room[line] + slack:
            return None
        width = widths[line]
        best = None
        after = room[line + 1] + slack
        for end in range(position + 1, total + 1):
            if rest[end] > after or not allowed[end]:
                # Too much left for the lines below, or no break here: the
                # width only matters to know when to stop, checked below.
                if rest[position] - rest[end] > width + slack + hung:
                    break
                continue
            used = spans.get((position, end))
            if used is None:
                used = spans[position, end] = _visible_width(joined[position:end], measure, hanging)
            if used > width:
                break
            tail = solve(end, line + 1)
            if tail is None:
                continue
            candidate = joined[position:end]
            empty = (width - used) / max(1.0, width)
            cost = tail[0] + empty * empty
            if orphan_control and line == count - 1 and len(candidate) <= 2:
                cost += 1.8
            if best is None or cost < best[0]:
                best = (cost, (candidate, *tail[1]))
        return best

    result = solve(0, 0)
    return list(result[1]) if result else None


# Words that read badly at the end of a line: the reader stops on «de» or
# «la» and has to carry it to the next line to make sense of it.
_TRAILING_WORDS = {
    "es": frozenset(
        "a al ante con de del el en la las lo los mi mis me ni o para por que se si sin "
        "su sus te tu tus u un una unos unas y e".split()
    ),
    "en": frozenset("a an and at by for from in of on or the to with my your his her its".split()),
}
TRAILING_WORD_COST = 0.6
SHORT_LINE_COST = 0.35
SENTENCE_BREAK_BONUS = 0.3


def _line_penalty(candidate_words: tuple[str, ...], line: int, count: int, language: str,
                  orphan_control: bool) -> float:
    """Extra cost of one line besides the empty space it leaves."""
    cost = 0.0
    last = line == count - 1
    if not last:
        trailing = _TRAILING_WORDS.get(language) or _TRAILING_WORDS["es"]
        word = candidate_words[-1].strip("«»\"'¡¿([").casefold()
        if word in trailing and len(candidate_words) > 1:
            cost += TRAILING_WORD_COST
        if orphan_control and count >= 3 and len(candidate_words) == 1 and len(candidate_words[0]) < 6:
            cost += SHORT_LINE_COST  # a lone short word in the middle of the balloon
        # Ending a line where a sentence ends lets each line read on its own.
        ending = candidate_words[-1].rstrip("»\"')")
        if ending.endswith(("?", "!", ".", "…")):
            cost -= SENTENCE_BREAK_BONUS
        elif ending.endswith((",", ";", ":")):
            cost -= SENTENCE_BREAK_BONUS / 3
    elif orphan_control and len(candidate_words) == 1 and len(candidate_words[0]) < 8:
        cost += 2.2
    return cost


def _word_wrap(
    text: str, widths: list[float], measure: Callable[[str], float], language: str,
    hyphenate: bool, orphan_control: bool, hanging: bool,
) -> list[str] | None:
    words = " ".join(str(text).replace("\n", " ").split()).split()
    count, total = len(widths), len(words)
    # What is left to place is always the end of the text, so the word and the
    # letter where it starts say everything about it.
    space = float(measure(" ")) if total > 1 else 0.0
    rest = [0.0] * (total + 1)
    for index in range(total - 1, -1, -1):
        rest[index] = float(measure(words[index])) + (space + rest[index + 1] if index + 1 < total else 0.0)
    # Room left from each line on: a break hides one space, and the mark that
    # hangs outside is never wider than the widest one.
    hung = max((float(measure(word[-1])) for word in words if word[-1] in HANGING_PUNCTUATION), default=0.0) \
        if hanging else 0.0
    room = [0.0] * (count + 1)
    for line in range(count - 1, -1, -1):
        room[line] = room[line + 1] + widths[line] + space + hung * 0.42
    slack = 1.0 + (rest[0] if total else 0.0) * 0.03  # kerning lost or won at a cut

    @lru_cache(maxsize=None)
    def solve(start: int, offset: int, line: int):
        if start == total:
            return (0.0, ()) if line == count else None
        if line >= count:
            return None
        first = words[start][offset:]
        left = rest[start] if not offset else float(measure(first)) + (
            space + rest[start + 1] if start + 1 < total else 0.0)
        if left > room[line] + slack:
            return None  # not even filling every line that is left
        width = widths[line]
        best = None
        candidate = ""
        for end in range(start + 1, total + 1):
            candidate = first if end == start + 1 else f"{candidate} {words[end - 1]}"
            used = _visible_width(candidate, measure, hanging)
            if used > width:
                break
            if language == "ko" and end < total:
                # Korean uses spaces like a word language, while its paired
                # punctuation follows the same non-starter rules as CJK.
                if candidate[-1] in CJK_OPENING or words[end][:1] in CJK_CLOSING:
                    continue
            tail = solve(end, 0, line + 1)
            if tail is not None:
                empty = (width - used) / max(1.0, width)
                cost = tail[0] + empty * empty + _line_penalty(
                    (first, *words[start + 1:end]), line, count, language, orphan_control)
                if best is None or cost < best[0]:
                    best = (cost, (candidate, *tail[1]))
        if best is not None or not hyphenate or language != "es":
            return best
        for points_of, penalty in ((spanish_hyphen_points, 0.08), (_emergency_hyphen_points, 0.5)):
            base = ""
            for index in range(start, total):
                word = first if index == start else words[index]
                if base and float(measure(base)) > width + hung:
                    break  # the words before it already fill the line
                for point in reversed(points_of(word)):
                    if penalty == 0.5 and unicodedata.category(word[point]).startswith("M"):
                        continue
                    candidate = f"{base} {word[:point]}-".strip()
                    used = _visible_width(candidate, measure, hanging)
                    if used > width:
                        continue
                    tail = solve(index, (offset if index == start else 0) + point, line + 1)
                    if tail is None:
                        continue
                    empty = (width - used) / max(1.0, width)
                    cost = tail[0] + empty * empty + penalty
                    if best is None or cost < best[0]:
                        best = (cost, (candidate, *tail[1]))
                base = f"{base} {word}".strip()
            if best is not None:
                return best
        return best

    result = solve(0, 0, 0)
    return list(result[1]) if result else None


def linguistic_wrap(
    text: str, widths: list[float], measure: Callable[[str], float], language: str = "auto",
    hyphenate: bool = True, orphan_control: bool = True, hanging: bool = True,
) -> list[str] | None:
    """Wrap text without ever removing an explicit line break.

    ``widths`` describes the exact number of visual rows requested by the
    layout engine. Hard breaks partition those rows; the dynamic allocator may
    wrap inside each paragraph but can never join two user-authored lines.
    """
    normalized = str(text).replace("\r\n", "\n").replace("\r", "\n")
    selected = detect_language(normalized, language)
    paragraphs = normalized.split("\n")
    if len(widths) < len(paragraphs):
        return None

    def wrap_paragraph(paragraph: str, paragraph_widths: list[float]) -> list[str] | None:
        if not paragraph:
            return [""] if len(paragraph_widths) == 1 else None
        if selected in {"zh", "ja"}:
            return _cjk_wrap(paragraph, paragraph_widths, measure, orphan_control, hanging)
        if selected == "ko" and not re.search(r"\s", paragraph.strip()):
            return _cjk_wrap(paragraph, paragraph_widths, measure, orphan_control, hanging)
        return _word_wrap(
            paragraph, paragraph_widths, measure, selected,
            hyphenate, orphan_control, hanging,
        )

    @lru_cache(maxsize=4096)
    def allocate(paragraph_index: int, width_index: int):
        if paragraph_index == len(paragraphs):
            return (0.0, ()) if width_index == len(widths) else None
        remaining_paragraphs = len(paragraphs) - paragraph_index - 1
        maximum = len(widths) - width_index - remaining_paragraphs
        if maximum < 1:
            return None
        paragraph = paragraphs[paragraph_index]
        counts = (1,) if not paragraph else range(1, maximum + 1)
        if not remaining_paragraphs:
            # The last paragraph takes every line that is left, or nothing fits.
            counts = (maximum,) if paragraph or maximum == 1 else ()
        best = None
        for count in counts:
            selected_widths = list(widths[width_index:width_index + count])
            lines = wrap_paragraph(paragraph, selected_widths)
            if lines is None:
                continue
            tail = allocate(paragraph_index + 1, width_index + count)
            if tail is None:
                continue
            ragged = sum(
                ((line_width - _visible_width(line, measure, hanging)) / max(1.0, line_width)) ** 2
                for line, line_width in zip(lines, selected_widths)
            )
            result = (ragged + tail[0], (tuple(lines), *tail[1]))
            if best is None or result[0] < best[0]:
                best = result
        return best

    result = allocate(0, 0)
    if result is None:
        return None
    return [line for paragraph_lines in result[1] for line in paragraph_lines]


def font_supports_text(family, text: str) -> bool:
    try:
        from PySide6.QtGui import QFont, QRawFont
        font = QFont(family) if isinstance(family, QFont) else QFont(str(family))
        raw = QRawFont.fromFont(font)
        if not raw.isValid():
            return True

        def supported(char: str) -> bool:
            category = unicodedata.category(char)
            if char.isspace() or category.startswith("C") or raw.supportsCharacter(ord(char)):
                return True
            decomposed = unicodedata.normalize("NFD", char)
            if decomposed != char:
                return all(
                    unicodedata.category(part).startswith("M") or raw.supportsCharacter(ord(part))
                    for part in decomposed
                )
            return category.startswith("M")

        return all(supported(char) for char in str(text))
    except Exception:
        return True
