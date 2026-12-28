"""Text cleaning and chunking. This is the reference: the Kotlin version must give the same result.

Any change here changes stored chunks, so raise CHUNKER_VERSION with it. The app then re-indexes.
Offsets count Unicode code points. Kotlin counts UTF-16 units and has to convert.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

CHUNKER_VERSION = 1
MAX_TOKENS = 256
OVERLAP_TOKENS = 32

_SPACES = re.compile(r"[ \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]+")
_DROPPED = re.compile(r"[\u0000-\u0008\u000b-\u001f\u007f\u00ad\u200b\u2060\ufeff]")
_HEADING = re.compile(r"#{1,6} +(.+)")
_WORD = re.compile(r"\S+")
_ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "prof", "st", "vs", "e.g", "i.e"}
_BEFORE_NUMBERS = {"no", "fig", "vol", "p", "pp"}


def clean(text: str) -> str:
    """Joins split accents, removes invisible characters, and tidies spaces and blank lines.

    Indentation is kept, because it carries meaning in code.
    """
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = _DROPPED.sub("", text)
    lines = []
    for line in text.split("\n"):
        body = line.lstrip(" \t")
        indent = line[: len(line) - len(body)].replace("\t", "    ")
        lines.append((indent + _SPACES.sub(" ", body)).rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")


@dataclass(frozen=True)
class Chunk:
    """A continuous part of the document: `text == document[start:end]`."""

    start: int
    end: int
    text: str
    heading: str


@dataclass(frozen=True)
class _Unit:
    start: int
    end: int
    heading: str
    new_section: bool


def _sentence_ends(text: str) -> list[int]:
    """Positions right after each sentence, not counting the space that follows."""
    ends = []
    for match in re.finditer(r"[.!?]+[\"')\]\u201d\u2019]*(?=\s)", text):
        # Short windows keep this fast on documents that are one huge paragraph.
        before = re.search(r"[\w.]*$", text[max(0, match.start() - 12) : match.start()]).group().lower()
        following = text[match.end() : match.end() + 12].lstrip()
        is_initial = len(before) == 1 and before.isalpha()
        is_number_label = before in _BEFORE_NUMBERS and following[:1].isdecimal()
        if match.group() == "." and (before in _ABBREVIATIONS or is_initial or is_number_label):
            continue
        # A lowercase letter means the sentence goes on, for example after "approx. ten".
        # Not `islower()`: Android counts fewer characters as lowercase than Python.
        if following and unicodedata.category(following[0]) == "Ll":
            continue
        ends.append(match.end())
    return ends


def _units(document: str) -> list[_Unit]:
    """Splits into sentences, or into lines inside lists and code. Headings start a new section."""
    units: list[_Unit] = []
    heading, new_section, in_code, position = "", False, False, 0
    paragraph: list[tuple[int, int]] = []

    def add(start: int, end: int) -> None:
        nonlocal new_section
        if document[start:end].strip():
            units.append(_Unit(start, end, heading, new_section))
            new_section = False

    def flush() -> None:
        if not paragraph:
            return
        start, end = paragraph[0][0], paragraph[-1][1]
        paragraph.clear()
        previous = start
        for cut in [*(start + e for e in _sentence_ends(document[start:end])), end]:
            while previous < cut and document[previous].isspace():
                previous += 1
            add(previous, cut)
            previous = cut

    for line in document.split("\n"):
        start, end = position, position + len(line)
        position = end + 1
        fence = line.lstrip().startswith("```")
        if in_code or fence:
            flush()
            add(start, end)
            in_code = in_code != fence
        elif match := _HEADING.fullmatch(line):
            flush()
            heading, new_section = match.group(1).strip(), True
            add(start, end)
        elif not line.strip():
            flush()
        elif re.match(r"\s*(?:[-*+\u2022]|\d+[.)])\s", line):
            flush()
            add(start, end)
        else:
            paragraph.append((start, end))
    flush()
    return units


def _split_long(document: str, unit: _Unit, count: Callable[[str], int], limit: int) -> list[_Unit]:
    """Cuts a unit that is too long at the word border closest to its middle, again and again."""
    if count(document[unit.start : unit.end]) <= limit or unit.end - unit.start < 2:
        return [unit]
    middle = (unit.start + unit.end) / 2
    words = [m.start() for m in _WORD.finditer(document, unit.start, unit.end)][1:]
    cut = min(words, key=lambda p: abs(p - middle)) if words else int(middle)
    left_end = cut
    while document[left_end - 1].isspace():
        left_end -= 1
    left = _Unit(unit.start, left_end, unit.heading, unit.new_section)
    right = _Unit(cut, unit.end, unit.heading, False)
    return _split_long(document, left, count, limit) + _split_long(document, right, count, limit)


def chunk(
    document: str,
    count: Callable[[str], int],
    max_tokens: int = MAX_TOKENS,
    overlap_tokens: int = OVERLAP_TOKENS,
) -> list[Chunk]:
    """Packs whole sentences into chunks of up to `max_tokens`.

    The last sentences of a chunk are repeated in the next one, up to `overlap_tokens`. A heading
    starts a new chunk once the current one is at least half full. `document` must be cleaned, and
    `count` must return the number of tokens without special tokens.
    """
    units = [p for u in _units(document) for p in _split_long(document, u, count, max_tokens)]
    sizes = [count(document[u.start : u.end]) for u in units]
    chunks: list[Chunk] = []
    first, total = 0, 0

    def close(last: int) -> None:
        start, end = units[first].start, units[last].end
        chunks.append(Chunk(start, end, document[start:end], units[first].heading))

    for i, unit in enumerate(units):
        section_break = unit.new_section and total * 2 >= max_tokens
        if i > first and (total + sizes[i] > max_tokens or section_break):
            close(i - 1)
            keep = i
            if not section_break:
                carried = 0
                while keep - 1 > first and carried + sizes[keep - 1] <= overlap_tokens:
                    keep -= 1
                    carried += sizes[keep]
                if carried + sizes[i] > max_tokens:
                    keep = i
            first, total = keep, sum(sizes[keep:i])
        total += sizes[i]
    if units:
        close(len(units) - 1)
    return chunks


def embedding_text(title: str, chunk: Chunk) -> str:
    """What the search model reads. The title and heading say what a chunk is about."""
    parts = [title] if title else []
    if chunk.heading and chunk.heading != title and chunk.heading not in chunk.text[: len(chunk.heading) + 8]:
        parts.append(chunk.heading)
    return "\n".join([*parts, chunk.text])
