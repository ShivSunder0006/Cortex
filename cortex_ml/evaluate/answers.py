"""Scores short cited answers such as "The budget is 42,000 euros [2]." without a language model."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

# The exact reply models are trained to give when the documents do not hold the answer.
NOT_FOUND = "Not found in your documents."

_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_ARTICLES = {"a", "an", "the"}


@dataclass(frozen=True)
class Expected:
    """What a correct answer contains.

    `required` holds one entry per value the answer needs. Each entry lists accepted spellings.
    An empty `required` means the question cannot be answered from the documents.
    """

    required: Sequence[Sequence[str]] = ()
    other_times: Sequence[str] = ()
    documents: frozenset[str] = field(default_factory=frozenset)

    @property
    def answerable(self) -> bool:
        return bool(self.required)


def words(text: str) -> list[str]:
    """Lowercase words without punctuation. "3.5" and "2026-03-01" stay whole, "1,200" becomes "1200"."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    found = re.findall(r"\d+(?:[.:/-]\d+)+|[^\W_]+", text)
    return [w for w in found if w not in _ARTICLES]


def contains(text: str, value: str) -> bool:
    """True if the words of `value` appear next to each other, in order. "12" is not in "120"."""
    haystack, needle = words(text), words(value)
    if not needle:
        raise ValueError(f"an expected value has no words: {value!r}")
    return any(haystack[i : i + len(needle)] == needle for i in range(len(haystack) - len(needle) + 1))


def without_citations(answer: str) -> str:
    return _CITATION.sub(" ", answer)


def abstained(answer: str) -> bool:
    return words(answer)[:2] == ["not", "found"]


def cited(answer: str, sources: Sequence[str]) -> list[str]:
    """The distinct documents behind the [n] marks, in order. `None`-like numbers are kept as "?"."""
    out: list[str] = []
    for mark in _CITATION.findall(answer):
        for number in mark.split(","):
            n = int(number)
            document = sources[n - 1] if 1 <= n <= len(sources) else "?"
            if document not in out:
                out.append(document)
    return out


def score_answer(answer: str, sources: Sequence[str], expected: Expected) -> dict[str, float]:
    """`sources` are the document IDs shown to the model, so [1] means the first of them.

    Only metrics that apply to the question are returned. Averages then cover the right questions.
    """
    refused = abstained(answer)
    if not expected.answerable:
        return {"correct": float(refused), "false_answer": float(not refused)}
    body = without_citations(answer)
    right = not refused and all(any(contains(body, v) for v in spellings) for spellings in expected.required)
    documents = cited(answer, sources)
    hits = sum(d in expected.documents for d in documents)
    scores = {
        "correct": float(right),
        "false_refusal": float(refused),
        "citation_precision": hits / len(documents) if documents else 0.0,
        "citation_recall": hits / len(expected.documents) if expected.documents else 0.0,
    }
    if expected.other_times:
        scores["wrong_time"] = float(not right and any(contains(body, v) for v in expected.other_times))
    return scores


def by_metric(scores: Mapping[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    """Turns {question: {metric: value}} into {metric: {question: value}}."""
    out: dict[str, dict[str, float]] = {}
    for question, values in scores.items():
        for metric, value in values.items():
            out.setdefault(metric, {})[question] = value
    return out
