"""Reciprocal rank fusion with the same constants as ChunkIndex.kt."""

from __future__ import annotations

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
