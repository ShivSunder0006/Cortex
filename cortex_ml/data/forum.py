"""Reads Stack Exchange posts as pairs of a short question and the best answer.

The data set has no titles, only the text of a post. A post is used if one of its questions can be understood
without the rest, because people type short questions into a search box and not whole posts.

Some posts in the data set carry the answers of another question. hard_negatives.py therefore keeps only pairs
whose answer can be found with the question.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from cortex_ml.evaluate.answers import words

# Words that point to something said earlier. "Does it work for them?" cannot be searched for.
POINTS_BACK = frozenset(
    """this that these those it its they them their he him his she her there here such above below so same
    both either former latter another other else edit""".split()  # noqa: SIM905
)
LITTLE = frozenset(
    """a an the and or but if of in on at to for from by with as is are was were be been do does did have
    has had can could will would should may might must i me my we us our you your what which who
    whom whose when where why how any some all not no anyone anybody someone something anything way
    ways best good better possible know think want need like just really get make use using about
    than then also more most much many difference s t m re ve d question answer""".split()  # noqa: SIM905
)
MIN_WORDS, MAX_WORDS, MIN_CONTENT = 5, 30, 3
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class Post:
    question: str
    answer: str
    credit: str


class _Text(HTMLParser):
    """Plain text without code, quotes and pictures. Blocks end with a new line."""

    SKIP = frozenset({"pre", "code", "blockquote", "script", "style"})
    BLOCKS = frozenset({"p", "li", "br", "h1", "h2", "h3", "h4", "div", "tr"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.depth = 0
        self.skipped = 0

    def handle_starttag(self, tag, attrs):
        self.depth += tag in self.SKIP

    def handle_endtag(self, tag):
        self.depth -= tag in self.SKIP and self.depth > 0
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.depth:
            self.skipped += len(data)
        else:
            self.parts.append(data)


def plain_text(post: str) -> tuple[str, int]:
    """The text, and how many characters of code and quotes were left out."""
    parser = _Text()
    parser.feed(post)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).split("\n"))
    return "\n".join(line for line in lines if line), parser.skipped


def short_question(text: str) -> str | None:
    """The question with the most content among those that make sense alone, the first one if equal."""
    best, most = None, MIN_CONTENT - 1
    for sentence in SENTENCE.split(text):
        sentence = sentence.strip()
        if not sentence.endswith("?") or "http" in sentence:
            continue
        found = words(sentence)
        if not MIN_WORDS <= len(found) <= MAX_WORDS or POINTS_BACK & set(found):
            continue
        content = len(set(found) - LITTLE)
        if content > most:
            best, most = sentence, content
    return best


def cut(text: str, max_words: int) -> str:
    """Whole sentences up to the limit. Lines stay lines."""
    kept: list[str] = []
    count = 0
    for line in text.split("\n"):
        taken = []
        for sentence in SENTENCE.split(line):
            count += len(sentence.split())
            if count > max_words:
                return "\n".join([*kept, *([" ".join(taken)] if taken else [])])
            taken.append(sentence)
        kept.append(" ".join(taken))
    return "\n".join(kept)


def read_post(row: dict, min_score: int, max_words: int) -> Post | None:
    best = max(row["answers"], key=lambda a: (a["pm_score"], a["selected"], -a["answer_id"]))
    if best["pm_score"] < min_score:
        return None
    question = short_question(plain_text(row["question"])[0])
    if question is None:
        return None
    text, skipped = plain_text(best["text"])
    if skipped > len(text):  # mostly code or quotes
        return None
    link = f"{row['metadata'][1]}/a/{best['answer_id']}"
    return Post(question, cut(text, max_words), f"{html.unescape(best['author'] or 'unknown')}, {link}")


def read_site(file: Path, amount: int, min_score: int, max_words: int) -> list[Post]:
    """The first `amount` usable posts of a site."""
    import pyarrow.parquet as pq

    posts: list[Post] = []
    for batch in pq.ParquetFile(file).iter_batches(
        batch_size=1000, columns=["question", "answers", "metadata"]
    ):
        for row in batch.to_pylist():
            if post := read_post(row, min_score, max_words):
                posts.append(post)
                if len(posts) == amount:
                    return posts
    return posts
