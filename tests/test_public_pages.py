from collections import Counter
from pathlib import Path

import yaml

from cortex_ml.data.public_pages import choose_digital, plain, wrong_queries

FOLDER = Path(__file__).parent.parent / "fixtures" / "pages"


def load(name):
    return yaml.safe_load((FOLDER / name).read_text(encoding="utf-8"))


def test_the_real_pages_have_the_planned_mix_and_two_questions_each():
    pages, queries = load("public.yaml")["pages"], load("public_queries.yaml")
    assert Counter((p["capture"], p["language"]) for p in pages) == {
        ("photo", "en"): 10, ("photo", "hi"): 10, ("clean", "en"): 2, ("clean", "hi"): 2,
    }  # fmt: skip
    assert {p["id"] for p in pages} == queries.keys()
    asked = [q["q"] for two in queries.values() for q in two]
    assert len(asked) == len(set(asked)) == 48


def test_four_digital_pages_come_from_each_pdf():
    chosen = load("digital_en.yaml")
    assert [len(set(c["pages"])) for c in chosen] == [4, 4, 4, 4]


def test_short_pages_are_not_chosen():
    long = "word " * 100
    assert choose_digital({"a": ["short", long, long, "", long, long]}) == {"a": [2, 3, 5, 6]}


def test_an_answer_that_is_not_on_the_page_is_found():
    good = [{"q": "Who?", "a": "Ada L."}, {"q": "When?", "a": "8 May"}]
    texts = {"p": plain("AdaL. came on 8  May"), "other": ""}
    assert wrong_queries({"p": good}, texts) == ["other: no questions"]
    bad = [good[0], {"q": "Where?", "a": "Rome"}]
    assert wrong_queries({"p": bad, "other": good}, texts)[-1] == "p: 'Rome' is not there"
