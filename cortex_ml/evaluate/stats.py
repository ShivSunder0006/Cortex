"""Bootstrap intervals, so a small difference is not mistaken for a real one."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

SAMPLES = 10_000


@dataclass(frozen=True)
class Interval:
    mean: float
    low: float
    high: float

    @property
    def above_zero(self) -> bool:
        return self.low > 0

    def __str__(self) -> str:
        return f"{self.mean:.3f} [{self.low:.3f}, {self.high:.3f}]"


def mean_interval(
    values: Mapping[str, float], groups: Mapping[str, str] | None = None, seed: int = 0
) -> Interval:
    """Mean with a 95% percentile bootstrap interval.

    Give `groups` when questions are not independent, for example several questions about the same
    documents. Whole groups are then resampled, which gives an honest, wider interval.
    """
    if not values:
        raise ValueError("no values to average")
    totals: dict[str, list[float]] = {}
    for question, value in values.items():
        totals.setdefault(groups[question] if groups else question, []).append(value)
    sums = np.array([sum(v) for v in totals.values()])
    counts = np.array([len(v) for v in totals.values()])
    rng = np.random.default_rng(seed)
    means = np.empty(SAMPLES)
    for start in range(0, SAMPLES, 1000):
        picks = rng.integers(0, len(sums), size=(1000, len(sums)))
        means[start : start + 1000] = sums[picks].sum(1) / counts[picks].sum(1)
    low, high = np.percentile(means, [2.5, 97.5])
    return Interval(float(sums.sum() / counts.sum()), float(low), float(high))


def paired_difference(
    new: Mapping[str, float], old: Mapping[str, float], groups: Mapping[str, str] | None = None, seed: int = 0
) -> Interval:
    """How much better `new` is, question by question. Both must cover the same questions."""
    if new.keys() != old.keys():
        raise ValueError("the two systems were not scored on the same questions")
    return mean_interval({q: new[q] - old[q] for q in new}, groups, seed)
