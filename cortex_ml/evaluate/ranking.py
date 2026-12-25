"""Search metrics with the same definitions as trec_eval, which BEIR also uses.

A run maps each question to its ranked document IDs, best first. Qrels map each question to the
relevance grade of its documents. Grades of zero or less mean not relevant.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

Grades = dict[str, int]
Run = dict[str, list[str]]


def _dcg(gains: Sequence[int]) -> float:
    return sum(gain / math.log2(position + 2) for position, gain in enumerate(gains))


def ndcg(ranked: Sequence[str], grades: Grades, k: int) -> float:
    ideal = _dcg(sorted((g for g in grades.values() if g > 0), reverse=True)[:k])
    return _dcg([max(grades.get(d, 0), 0) for d in ranked[:k]]) / ideal if ideal else 0.0


def recall(ranked: Sequence[str], grades: Grades, k: int) -> float:
    relevant = {d for d, g in grades.items() if g > 0}
    return len(relevant.intersection(ranked[:k])) / len(relevant) if relevant else 0.0


def reciprocal_rank(ranked: Sequence[str], grades: Grades, k: int) -> float:
    return next((1 / i for i, d in enumerate(ranked[:k], 1) if grades.get(d, 0) > 0), 0.0)


def average_precision(ranked: Sequence[str], grades: Grades, k: int) -> float:
    relevant = sum(g > 0 for g in grades.values())
    found, total = 0, 0.0
    for i, d in enumerate(ranked[:k], 1):
        if grades.get(d, 0) > 0:
            found += 1
            total += found / i
    return total / relevant if relevant else 0.0


METRICS: dict[str, tuple[Callable[[Sequence[str], Grades, int], float], int]] = {
    "ndcg@10": (ndcg, 10),
    "recall@5": (recall, 5),
    "recall@10": (recall, 10),
    "mrr@10": (reciprocal_rank, 10),
    "map@100": (average_precision, 100),
}


def score_run(run: Run, qrels: dict[str, Grades]) -> dict[str, dict[str, float]]:
    """Every metric for every question that has a relevant document. A missing result scores zero."""
    questions = [q for q, grades in qrels.items() if any(g > 0 for g in grades.values())]
    for q in questions:
        if len(set(run.get(q, []))) != len(run.get(q, [])):
            raise ValueError(f"question {q} lists a document twice")
    return {
        name: {q: metric(run.get(q, []), qrels[q], k) for q in questions}
        for name, (metric, k) in METRICS.items()
    }
