"""Choosing wrong passages: nothing that may be right gets through."""

import json

import numpy as np
import pytest

from cortex_ml.data import hard_negatives as hard
from cortex_ml.data.hard_negatives import Question, pick, plain, rare_words

TEXTS = [
    plain(t) for t in ["The kiln is red", "The kiln costs 40 euros", "An old kiln", "A blue kiln", "Soup"]
]


def choose(question, proposals, limit=2.0, same=(), keep=4, score=None):
    return pick(question, proposals, score or dict.fromkeys(range(5), 0.5), TEXTS, limit, set(same), keep)


def test_lists_take_turns():
    assert choose(Question("q", "notes", [0]), [[1, 2], [4, 3]], keep=3) == [1, 4, 2]


def test_whatever_may_be_right_is_skipped():
    q = Question("What does it cost?", "notes", right=[0], never={2}, answers={plain("40 euros")})
    assert choose(q, [[0, 1, 2, 3, 4], []], same={4}) == [3]


def test_passages_scored_like_the_right_one_are_skipped():
    score = {0: 0.80, 1: 0.90, 2: 0.79, 3: 0.60, 4: 0.10}
    assert choose(Question("q", "squad", [0]), [[1, 0, 2, 3, 4]], limit=0.78, score=score) == [3, 4]


def test_answers_match_whole_words():
    assert choose(Question("q", "squad", answers={plain("cost")}), [[1]]) == [1]


def test_common_words_are_left_out_unless_nothing_else_is_there():
    assert rare_words("Where is the kiln?", {"where", "is", "the"}) == "kiln"
    assert rare_words("Where is the", {"where", "is", "the"}) == "where is"


def test_whole_run(tmp_path, monkeypatch):
    pytest.importorskip("torch")
    pairs = [{"question": f"Which colour has kiln {w}?", "title": w, "text": f"Kiln {w} is {c}.",
              "source": "squad"}
             for w, c in [("ada", "red"), ("bob", "blue"), ("cid", "green"), ("dan", "red")]]  # fmt: skip
    notes = [{"id": f"n-{i}", "library": lib, "title": "Kiln", "text": t}
             for i, (lib, t) in enumerate([("a", "It now costs 50."), ("a", "It cost 40."), 
                                           ("a", "It is loud."),
                                           ("b", "It is heavy.")])]  # fmt: skip
    asked = [{"library": "a", "text": "What does the kiln cost now?", "required": [["50"]],
              "documents": ["n-0"], "other_time_documents": ["n-1"]},
             {"library": "a", "text": "Which kiln would be best?", "required": [["50"]],
              "documents": ["n-0"], "other_time_documents": []},
             {"library": "a", "text": "Who built it?", "required": [], "documents": [],
              "other_time_documents": []}]  # fmt: skip
    for name, rows in [("pairs", pairs), ("notes", notes), ("questions", asked)]:
        (tmp_path / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    monkeypatch.setattr(hard, "public_answers", lambda _: {plain(pairs[0]["question"]): {plain("red")}})
    config = {"pairs": tmp_path / "pairs.jsonl", "pairs_config": "", "notes": tmp_path, "candidates": 4,
              "keep": 4, "common_word": 0.9, "margin": 0.02, "same_passage": 0.97}  # fmt: skip
    passages, questions = hard.load(config)
    assert len(passages) == 8 and [q.source for q in questions] == ["squad"] * 4 + ["notes"]
    vectors = np.eye(8, dtype=np.float16)
    found = list(hard.mine(config, passages, questions, vectors[[0, 1, 2, 3, 4]], vectors))
    # "dan" is red too. The old price is neither right nor wrong, and other people's notes stay out.
    assert set(found[0][1]) == {1, 2}
    assert found[4][0].right == [4] and found[4][1] == [6]


def test_a_question_whose_answer_cannot_be_found_is_not_used(tmp_path):
    pytest.importorskip("torch")
    texts = ["Season the pan with oil.", "Russia is not on the gold standard.", "Feed the cat twice."]
    asked = ["How do I season a pan?", "How does price elasticity work?", "How often should I feed a cat?"]
    rows = [
        {"question": q, "title": "", "text": t, "source": "forum"} for q, t in zip(asked, texts, strict=True)
    ]
    (tmp_path / "pairs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    config = {"pairs": tmp_path / "pairs.jsonl", "must_find": True, "candidates": 1, "keep": 4,
              "common_word": 0.9, "margin": 0.02, "same_passage": 0.97}  # fmt: skip
    passages, questions = hard.load(config)
    vectors = np.eye(3, dtype=np.float16)
    found = list(hard.mine(config, passages, questions, vectors[[0, 2, 2]], vectors))
    assert [wrong is None for _, wrong in found] == [False, True, False]
