"""Short answers without a language model: marks the answer in a passage. Kotlin must do the same.

The model gives every piece of the text two numbers, one for "the answer starts here" and one for "it ends
here". The first piece, [CLS], stands for "there is no answer in this passage".
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from cortex_ml.evaluate.answers import NOT_FOUND, words

MAX_TOKENS = 384
QUESTION_TOKENS = 64
STRIDE = 128  # how far two parts of a long passage overlap
ANSWER_TOKENS = 30


def passage_text(title: str, text: str, day: str = "") -> str:
    head = f"{title} ({day})" if title and day else title or day
    return f"{head}\n{text}" if head else text


@dataclass(frozen=True)
class Window:
    """[CLS] question [SEP] part of the passage [SEP]"""

    ids: list[int]
    first: int  # where the passage starts in `ids`
    offsets: list[tuple[int, int]]  # characters of each passage piece


def load_tokenizer(file: str):
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(file)
    tokenizer.no_truncation()
    tokenizer.no_padding()
    tokenizer.encode_special_tokens = True  # "[SEP]" inside a document is plain text
    return tokenizer


def windows(tokenizer, questions: Sequence[str], passages: Sequence[str]) -> list[list[Window]]:
    cls, sep = tokenizer.token_to_id("[CLS]"), tokenizer.token_to_id("[SEP]")
    asked = tokenizer.encode_batch(list(questions), add_special_tokens=False)
    read = tokenizer.encode_batch(list(passages), add_special_tokens=False)
    out = []
    for q, p in zip(asked, read, strict=True):
        start_ids = [cls, *q.ids[:QUESTION_TOKENS], sep]
        room = MAX_TOKENS - len(start_ids) - 1
        parts, begin = [], 0
        while True:
            piece = slice(begin, begin + room)
            parts.append(Window([*start_ids, *p.ids[piece], sep], len(start_ids), p.offsets[piece]))
            if begin + room >= len(p.ids):
                break
            begin += room - STRIDE
        out.append(parts)
    return out


@dataclass(frozen=True)
class Span:
    text: str
    score: float  # how much better than "no answer"


def best_span(passage: str, parts: Sequence[Window], logits: Sequence[np.ndarray]) -> Span:
    """`logits[i]` has one row per piece of `parts[i]`, with the start and the end number."""
    best = Span("", -np.inf)
    nothing = min(float(x[0].sum()) for x in logits)
    for part, x in zip(parts, logits, strict=True):
        n = len(part.offsets)
        inside = x[part.first : part.first + n]
        for length in range(min(n, ANSWER_TOKENS)):
            total = inside[: n - length, 0] + inside[length:, 1]
            i = int(total.argmax())
            if total[i] - nothing > best.score:
                text = passage[part.offsets[i][0] : part.offsets[i + length][1]].strip()
                if words(text):
                    best = Span(text, float(total[i]) - nothing)
    return best


def answer_text(
    spans: Sequence[Span], days: Sequence[str], least: float, margin: float, newest: bool = False
) -> str:
    """At most two answers, each with the number of its passage, the newer passage first.

    `least` is the score an answer needs. A second, different answer is shown if it is at most `margin` worse.
    With `newest`, only the one from the newer passage is shown.
    """
    order = sorted((i for i, s in enumerate(spans) if s.score >= least), key=lambda i: -spans[i].score)
    if not order:
        return NOT_FOUND
    shown = order[:1]
    for i in order[1:]:
        if spans[i].score < spans[shown[0]].score - margin:
            break
        if words(spans[i].text) != words(spans[shown[0]].text):
            shown.append(i)
            break
    shown.sort(key=lambda i: days[i], reverse=True)
    return " ".join(f"{spans[i].text} [{i + 1}]." for i in (shown[:1] if newest else shown))
