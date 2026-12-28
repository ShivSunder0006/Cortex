"""Joins the results of keywords and vectors, with the same rules and constants as Search.kt."""

from __future__ import annotations

import unicodedata
from collections.abc import Hashable, Sequence

RRF_K = 60
CANDIDATES = 30


def fuse[T: Hashable](
    rankings: Sequence[Sequence[T]],
    limit: int,
    candidates: int = CANDIDATES,
    weights: Sequence[float] | None = None,
) -> list[T]:
    scores: dict[T, float] = {}
    for ranking, weight in zip(rankings, weights or [1.0] * len(rankings), strict=True):
        for position, item in enumerate(ranking[:candidates], 1):
            scores[item] = scores.get(item, 0.0) + weight / (RRF_K + position)
    return sorted(scores, key=lambda item: (-scores[item], item))[:limit]


def is_devanagari(question: str) -> bool:
    """Most letters are Devanagari. Vowel signs are no letters, so a mixed question counts fairly."""
    letters = [c for c in question if unicodedata.category(c)[0] == "L"]
    return 2 * sum("\u0900" <= c <= "\u097f" for c in letters) > len(letters)


def join[T: Hashable](question: str, keywords: Sequence[T], near: Sequence[T], limit: int) -> list[T]:
    """What the app shows. The search model knows English only, so for a question in Hindi the keywords come
    first and the vectors only fill up. The reason is in reports/retrieval/hindi_search.json.
    """
    if is_devanagari(question):
        return list(dict.fromkeys([*keywords[:CANDIDATES], *near[:CANDIDATES]]))[:limit]
    return fuse([keywords, near], limit)
