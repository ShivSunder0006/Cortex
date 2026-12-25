"""The prompt for cited answers. The app, the baselines and the fine-tuning data all use this one."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from cortex_ml.evaluate.answers import NOT_FOUND

# Raise this when the wording changes. Model packs name the version they were trained with.
# 2: no example sentence. Small models copied it as their answer, see reports/answers/prompt-v2.md.
PROMPT_VERSION = 2

SYSTEM = (
    "Answer the question using only the numbered sources from the user's documents. "
    "Give a short answer in one or two sentences. "
    "After each fact, put the number of its source in square brackets, such as [2]. "
    "Sources can be outdated, so check their dates. If sources disagree, give both versions. "
    f"If the sources do not contain the answer, reply only: {NOT_FOUND}"
)


@dataclass(frozen=True)
class Source:
    document: str
    title: str
    day: str
    text: str


def messages(question: str, asked_on: str, sources: Sequence[Source]) -> list[dict[str, str]]:
    listed = "\n\n".join(f"[{n}] {s.title} ({s.day})\n{s.text}" for n, s in enumerate(sources, 1))
    request = f"Sources:\n\n{listed}\n\nToday is {asked_on}.\nQuestion: {question}"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": request}]
