"""From the text as it is drawn in a box back to the text that was written.

A box shows its text in capitals, broken into lines and with long words
hyphenated. Whoever edits it on the page changes that drawing; what is kept is
the sentence, without those breaks.
"""
import re
from difflib import SequenceMatcher


def written_pieces(written: str, shown: str) -> list[str] | None:
    """What each shown character stands for, or None if it is another text."""
    pieces: list[str] = []
    at = 0
    for index, char in enumerate(shown):
        if at < len(written) and char.casefold() == written[at].casefold():
            pieces.append(written[at])
            at += 1
            continue
        if char.isspace():
            end = at
            while end < len(written) and written[end].isspace():
                end += 1
            pieces.append(written[at:end])  # empty: a break inside a word
            at = end
            continue
        if char == "-" and shown[index + 1:index + 2] == "\n":
            pieces.append("")
            continue
        end = at
        while end < len(written) and written[end].isspace():
            end += 1
        if pieces and end < len(written) and char.casefold() == written[end].casefold():
            pieces[-1] += written[at:end]  # a space the line break ate
            pieces.append(written[end])
            at = end + 1
            continue
        return None
    rest = written[at:]
    if rest.strip():
        return None
    if rest and pieces:
        pieces[-1] += rest
    return pieces


def edited_pieces(written: str, shown: str, edited: str) -> list[str]:
    """The same for a drawing that somebody has just changed by hand."""
    pieces = written_pieces(written, shown)
    if pieces is None:
        return list(edited)
    result: list[str] = []
    typed, typed_breaks = [], []
    for kind, start, end, new_start, new_end in SequenceMatcher(None, shown, edited, autojunk=False).get_opcodes():
        if kind == "equal":
            result += pieces[start:end]
        elif kind in {"insert", "replace"}:
            typed_breaks += [place for place in range(new_start, new_end) if edited[place] == "\n"]
            typed += range(new_start, new_end)
            result += edited[new_start:new_end]
    for place in typed_breaks:
        # The written break takes the place of the one the box had made there.
        for beside in (place - 1, place + 1):
            if 0 <= beside < len(result) and beside not in typed_breaks and result[beside].isspace():
                result[beside] = ""
    if shown.isupper() and not written.isupper():
        # Capitals are how the box is drawn. Inside a word that was in small
        # letters, what is typed in capitals to match goes in small letters.
        for word in re.finditer(r"\S+", edited):
            places = range(word.start(), word.end())
            new = [place for place in typed if place in places]
            if new and any(result[place].islower() for place in places if place not in new):
                for place in new:
                    if place > word.start():
                        result[place] = result[place].lower()
    return result
