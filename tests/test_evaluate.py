import json
from pathlib import Path

import pytest

from cortex_ml.evaluate.answers import (
    NOT_FOUND,
    Expected,
    abstained,
    by_metric,
    cited,
    contains,
    score_answer,
)
from cortex_ml.evaluate.ranking import score_run
from cortex_ml.evaluate.stats import mean_interval, paired_difference

GOLDEN = json.loads((Path(__file__).parents[1] / "fixtures" / "trec_eval_golden.json").read_text())
NAMES = {
    "ndcg@10": "ndcg_cut_10",
    "recall@5": "recall_5",
    "recall@10": "recall_10",
    "mrr@10": "recip_rank",
    "map@100": "map_cut_100",
}


@pytest.mark.parametrize("ours, theirs", NAMES.items())
def test_same_as_trec_eval(ours, theirs):
    scores = score_run(GOLDEN["run"], GOLDEN["qrels"])[ours]
    assert len(scores) == 40
    assert scores == pytest.approx({q: v[theirs] for q, v in GOLDEN["golden"].items()}, abs=1e-9)


def test_missing_results_count_as_zero_and_empty_questions_are_left_out():
    scores = score_run({}, {"q1": {"d": 1}, "q2": {"d": 0}})
    assert scores["ndcg@10"] == {"q1": 0.0}


def test_duplicate_documents_are_an_error():
    with pytest.raises(ValueError, match="twice"):
        score_run({"q": ["d", "d"]}, {"q": {"d": 1}})


def test_interval_covers_the_mean_and_is_repeatable():
    values = {str(i): float(i % 2) for i in range(200)}
    first = mean_interval(values)
    assert first == mean_interval(values)
    assert first.low < first.mean == 0.5 < first.high
    assert 0.12 < first.high - first.low < 0.16  # theory: 2 * 1.96 * 0.5 / sqrt(200) = 0.139


def test_related_questions_widen_the_interval():
    values = {str(i): float(i < 100) for i in range(200)}
    groups = {str(i): str(i // 20) for i in range(200)}
    alone, grouped = mean_interval(values), mean_interval(values, groups)
    assert grouped.high - grouped.low > 2 * (alone.high - alone.low)


def test_paired_difference():
    old = {str(i): (i % 10) / 10 for i in range(100)}
    better = {q: v + 0.05 for q, v in old.items()}
    assert paired_difference(better, old).above_zero
    assert not paired_difference(old, old).above_zero
    with pytest.raises(ValueError, match="same questions"):
        paired_difference({"1": 1.0}, old)


@pytest.mark.parametrize(
    "text, value, found",
    [
        ("The budget is 1,200 euros.", "1200 euros", True),
        ("It costs 120 euros", "12", False),
        ("Fired at 3.5 bar", "35", False),
        ("Due on 2026-03-01.", "2026-03-01", True),
        ("Ask Dr. Ada Quill", "ada quill", True),
        ("Ask Quill, Ada", "Ada Quill", False),
        ("Release v2.4.1 is out", "v2.4.1", True),
        ("Release v2.4.10 is out", "v2.4.1", False),
        ("glaze is Harrow Blue", "The Harrow Blue", True),
        ("the glaze is the Harrow Blue", "Harrow Blue", True),
    ],
)
def test_contains(text, value, found):
    assert contains(text, value) is found


def test_citations_are_read_in_all_forms():
    sources = ["a", "b", "c"]
    assert cited("One [1]. Two [2, 3]. Again [1].", sources) == ["a", "b", "c"]
    assert cited("Made up [7] and [0].", sources) == ["?"]


def test_scoring_an_answer():
    expected = Expected([["42,000 euros"]], other_times=["40,000 euros"], documents=frozenset({"new"}))
    sources = ["old", "new"]
    good = score_answer("It is 42000 euros [2].", sources, expected)
    assert good == {
        "correct": 1, "false_refusal": 0, "citation_precision": 1, "citation_recall": 1, "wrong_time": 0,
    }  # fmt: skip
    stale = score_answer("It is 40,000 euros [1].", sources, expected)
    assert (stale["correct"], stale["wrong_time"], stale["citation_precision"]) == (0, 1, 0)
    refused = score_answer(NOT_FOUND, sources, expected)
    assert (refused["correct"], refused["false_refusal"]) == (0, 1)


def test_a_citation_number_is_not_an_answer():
    assert (
        score_answer("See [12].", ["x"] * 12, Expected([["12"]], documents=frozenset({"x"})))["correct"] == 0
    )


def test_a_conflict_needs_both_values():
    expected = Expected([["cone 6"], ["cone 10"]], documents=frozenset({"a", "b"}))
    assert score_answer("Sources disagree: cone 6 [1] or cone 10 [2].", ["a", "b"], expected)["correct"] == 1
    assert score_answer("Cone 6 [1].", ["a", "b"], expected)["correct"] == 0


def test_unanswerable_questions():
    assert abstained(NOT_FOUND)
    assert score_answer(NOT_FOUND, [], Expected()) == {"correct": 1, "false_answer": 0}
    assert score_answer("It is 5.", [], Expected()) == {"correct": 0, "false_answer": 1}
    assert by_metric({"q": {"correct": 1.0}}) == {"correct": {"q": 1.0}}
