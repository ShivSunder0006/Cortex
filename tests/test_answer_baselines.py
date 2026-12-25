"""Choosing sources and scoring answers, without running a model."""

from cortex_ml.evaluate.answer_baselines import choose, sample, summarize, table
from cortex_ml.evaluate.answers import NOT_FOUND
from cortex_ml.generation.prompt import Source, messages

OWNERS = ["a", "a", "b", "c", "d"]
TEXTS = ["The start.", "The price is 40 euros.", "Paint is blue.", "Nothing.", "More."]


def question(documents, required, **more):
    base = {"type": "single", "thread": "t", "other_times": [], "text": "?", "asked_on": "2026-01-01"}
    return base | {"documents": documents, "required": required} | more


def test_the_passage_with_the_answer_is_always_shown():
    price = question(["a"], [["40"]])
    # The search only found the wrong part of document a, and other documents.
    assert choose([2, 0, 3, 4], OWNERS, TEXTS, price, 3) == [2, 0, 3]
    assert choose([2, 1, 0, 3], OWNERS, TEXTS, price, 3) == [2, 1, 0]
    assert choose([2, 3, 4], OWNERS, TEXTS, price, 2) == [2, 1]
    assert choose([2, 3, 4], OWNERS, TEXTS, question([], []), 2) == [2, 3]


def test_prompt_numbers_the_sources_and_gives_dates():
    prompt = messages("How much?", "2026-06-01", [Source("a", "Prices", "2025-01-02", "It is 40 euros.")])
    assert "[1] Prices (2025-01-02)\nIt is 40 euros." in prompt[1]["content"]
    assert "Today is 2026-06-01.\nQuestion: How much?" in prompt[1]["content"]
    assert NOT_FOUND in prompt[0]["content"]


def test_scores_and_table():
    questions = {
        "q1": question(["a"], [["40"]], other_times=["30"], type="updated"),
        "q2": question([], [], type="unanswerable", thread="u"),
    }
    sources = {q: [{"document": "a"}, {"document": "b"}] for q in questions}
    good = summarize({"q1": "It is 40 euros [1].", "q2": NOT_FOUND}, questions, sources)
    bad = summarize({"q1": "It is 30 euros [2].", "q2": "It is 5 [1]."}, questions, sources)
    assert (good["correct"]["mean"], bad["correct"]["mean"]) == (1, 0)
    assert (good["wrong_time"]["mean"], bad["wrong_time"]["mean"]) == (0, 1)
    assert good["citation_precision"]["mean"] == 1 and bad["false_answer"]["mean"] == 1
    change = {"mean": -1.0, "low": -1.0, "high": -1.0, "same_text": 0.0, "passes": False}
    results = {"big": good | {"bytes": 2e8}, "small": bad | {"bytes": 1e8, "change": change}}
    text = table({"sources": 2}, results, questions)
    assert "| big | 200 MB | 100.0 [100.0, 100.0] |" in text
    assert "| small | -100.0 [-100.0, -100.0] | 0% | no |" in text


def test_a_short_check_covers_every_type_and_can_be_scored():
    # Real files repeat the types in a fixed order, so taking every n-th question can miss one completely.
    kinds = ["single", "updated", "unanswerable", "single"] * 5
    rows = [
        question(
            ["a"] * (k != "unanswerable"),
            [["40"]] * (k != "unanswerable"),
            type=k,
            id=f"q{i}",
            other_times=["30"] * (k == "updated"),
        )
        for i, k in enumerate(kinds)
    ]
    chosen = {q["id"]: q for q in sample(rows, 6)}
    assert len(chosen) == 6
    assert {q["type"] for q in chosen.values()} == {"single", "updated", "unanswerable"}
    sources = {q: [{"document": "a"}] for q in chosen}
    assert summarize(dict.fromkeys(chosen, NOT_FOUND), chosen, sources)["false_answer"]["mean"] == 0
