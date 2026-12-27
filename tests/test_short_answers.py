import numpy as np
import pytest

tokenizers = pytest.importorskip("tokenizers")

from cortex_ml.data.answer_data import place  # noqa: E402
from cortex_ml.data.answer_notes import find_value, note_rows, odd_dates, refused  # noqa: E402
from cortex_ml.evaluate.answers import NOT_FOUND  # noqa: E402
from cortex_ml.evaluate.short_answers import (  # noqa: E402
    choose_careful_limits,
    choose_limits,
    f1,
    least_for_f1,
    score,
    squad_scores,
)
from cortex_ml.generation.spans import (  # noqa: E402
    MAX_TOKENS,
    Span,
    answer_text,
    best_span,
    passage_text,
    windows,
)


@pytest.fixture(scope="module")
def tokenizer():
    from tokenizers import Tokenizer, models, pre_tokenizers

    vocab = {w: i for i, w in enumerate(["[UNK]", "[CLS]", "[SEP]", "[PAD]"])}
    t = Tokenizer(models.WordLevel(vocab, unk_token="[UNK]"))
    t.pre_tokenizer = pre_tokenizers.WhitespaceSplit()
    return t


def test_finds_the_marked_words(tokenizer):
    text = passage_text("Shed", "The roof costs 420 euros in total.", "2025-01-02")
    [[part]] = windows(tokenizer, ["what does it cost"], [text])
    assert part.first == 6 and len(part.ids) == part.first + len(part.offsets) + 1
    x = np.zeros((len(part.ids), 2))
    at = [text[a:b] for a, b in part.offsets].index("420")
    x[part.first + at, 0], x[part.first + at + 1, 1], x[0] = 5, 4, 1
    assert best_span(text, [part], [x]) == Span("420 euros", 7.0)
    x[1, 0] = 99  # a mark inside the question does not count
    assert best_span(text, [part], [x]).text == "420 euros"


def test_a_long_passage_is_read_in_parts_that_overlap(tokenizer):
    text = " ".join(f"w{i}" for i in range(900))
    [parts] = windows(tokenizer, ["q " * 100], [text])
    assert len(parts) > 2 and all(len(p.ids) <= MAX_TOKENS for p in parts)
    seen = {o for p in parts for o in p.offsets}
    assert len(seen) == 900
    assert parts[1].offsets[0] < parts[0].offsets[-1]


def test_answers_name_their_passage():
    spans = [Span("4,450", 3.0), Span("blue", -9.0), Span("9,750", 4.0), Span("9,750", 3.9)]
    days = ["2025-01-01", "2025-01-01", "2025-05-01", "2025-06-01"]
    assert answer_text(spans, days, 5, 0) == NOT_FOUND
    assert answer_text(spans, days, 0, 0) == "9,750 [3]."
    assert answer_text(spans, days, 0, 2) == "9,750 [3]. 4,450 [1]."
    assert answer_text(spans, days, 0, 2, newest=True) == "9,750 [3]."


def test_an_old_value_next_to_the_right_one_is_not_strictly_correct():
    base = {"required": [["9,750"]], "other_times": ["4,450"], "documents": ["b"]}
    questions, sources = {"q": base}, {"q": [{"document": "a"}, {"document": "b"}]}
    both = score({"q": "9,750 [2]. 4,450 [1]."}, questions, sources)
    assert both["correct"]["q"] == 1 and both["strict"]["q"] == 0
    assert score({"q": "9,750 [2]."}, questions, sources)["strict"]["q"] == 1


def test_limits_prefer_fewer_answers_when_nothing_is_gained():
    questions = {"q": {"required": [["420"]], "other_times": [], "documents": ["a"]}}
    sources = {"q": [{"document": "a", "day": "2025-01-01"}, {"document": "b", "day": "2025-01-02"}]}
    spans = {"q": [Span("420", 3.0), Span("7", 2.5)]}
    assert choose_limits(spans, questions, sources, {"least": [0, 2, 9], "margin": [0, 1]}) == (2, 0)


def test_f1_and_its_limit():
    assert f1("the red barn", ["red barn", "barn"]) == 1
    assert f1("", []) == 1 and f1("x", []) == 0 and f1("", ["x"]) == 0
    rows = [{"answers": ["x"], "kind": "answer"}, {"answers": [], "kind": "other"}]
    spans = [Span("x", 2.0), Span("y", -1.0)]
    least = least_for_f1(spans, rows)
    assert squad_scores(spans, rows, least) == {"all": 1, "answer": 1, "other": 1}


def test_answer_place_after_cleaning():
    assert place("a cat and a cat", "cat", 11) == 12
    assert place("a dog", "cat", 0) is None


def test_careful_limits_refuse_what_has_no_answer():
    questions = {
        "a": {"required": [["420"]], "other_times": [], "documents": ["x"]},
        "b": {"required": [["7"]], "other_times": [], "documents": ["x"]},
        "c": {"required": [], "other_times": [], "documents": []},
        "d": {"required": [["7"]], "other_times": [], "documents": ["x"]},
    }
    sources = {q: [{"document": "x", "day": "2025-01-01"}] for q in questions}
    spans = {"a": [Span("420", 5.0)], "b": [Span("7", 0.5)], "c": [Span("red", 1.0)], "d": [Span("7", 0.6)]}
    config = {"least": [0, 2], "margin": [0], "newest": [False, True], "max_false_dev": 0.25}
    assert choose_careful_limits(spans, questions, sources, config)[0] == 2
    assert choose_careful_limits(spans, questions, sources, config | {"max_false_dev": 1})[0] == 0


NOTE = {"id": "n1-00", "library": "n1", "title": "Shed", "day": "2025-03-01"}


def test_notes_with_odd_dates_are_found():
    assert not odd_dates(NOTE | {"text": "Finished on 28 February 2025."})
    assert odd_dates(NOTE | {"text": "Finished on 2 March 2025."})
    assert odd_dates(NOTE | {"text": "Today, 2025-03-01, it rained."})


def test_filter_and_value_places():
    loose = {"type": "single", "text": "Who founded it?", "required": [["Individual"]]}
    assert refused(loose, {"Kim"}) and not refused(loose | {"required": [["David Kim"]]}, {"Kim"})
    assert refused(loose | {"type": "multi", "text": "Which one should I buy?"}, set())
    text = "It costs 4,450 euros, not 14,450 or 450."
    a, b = find_value(text, ["4,450"])
    assert text[a:b] == "4,450 euros"
    a, b = find_value(text, ["450"])
    assert (a, text[a:b]) == (36, "450")


def test_an_old_value_counts_only_for_questions_about_now():
    import random

    notes = {
        "n1-00": NOTE | {"text": "The roof costs 300 euros."},
        "n1-01": NOTE | {"id": "n1-01", "text": "The roof costs 420 euros."},
        "n1-02": NOTE | {"id": "n1-02", "text": "The dog sleeps."},
    }
    q = {"id": "n1-0-q01", "type": "updated", "text": "What does the roof cost?", "required": [["420"]],
         "other_times": ["300"], "documents": ["n1-01"], "other_time_documents": ["n1-00"]}  # fmt: skip
    rows = note_rows(q, notes, list(notes), 3, random.Random(1))
    assert [r["answers"] for r in rows] == [["420 euros"], ["300 euros"], []]
    rows = note_rows(q | {"type": "temporal"}, notes, list(notes), 3, random.Random(1))
    assert [r["kind"] for r in rows] == ["answer", "other", "other"]
