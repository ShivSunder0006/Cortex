from collections import Counter
from pathlib import Path

from cortex_ml.data.scanned_pages import draw, read_pages, table_of

PAGES = read_pages(Path(__file__).parent.parent / "fixtures" / "pages")


def test_the_groups_are_those_of_decision_0009():
    count = Counter((p["use"], p["capture"], p["language"]) for p in PAGES)
    five = {"en": 2, "hi": 2, "mix": 1}
    for use in ("notes", "tables", "worksheets"):
        for capture in ("scan", "photo"):
            assert {n: count[use, capture, n] for n in five} == five
    assert {n: count["articles", "photo", n] for n in five} == five
    # The other four article scans are real old pages. They are not written by us.
    assert count["articles", "scan", "mix"] == 1
    assert count["digital", "digital", "hi"] == 4
    assert len(PAGES) == 40


def test_each_page_has_two_questions():
    assert all(len(p["queries"]) == 2 for p in PAGES)
    questions = [q["q"] for p in PAGES for q in p["queries"]]
    assert len(set(questions)) == len(questions)


def test_amounts_are_calculated():
    rows = table_of(
        {"items": [["Pen", 3, 1.5], ["Ink", 1, 4.25]], "head": ["", "", "", ""], "tax": ["VAT", 0.2],
         "total": ["Net", "Total"], "currency": "£"}
    )  # fmt: skip
    assert [r[3] for r in rows[1:]] == ["4.50", "4.25", "8.75", "1.75", "£10.50"]


def test_text_cannot_break_the_page():
    page = {"font": "Arial", "blocks": [{"title": "a < b"}, {"text": "50% & more"}]}
    assert "a &lt; b" in draw(page) and "50% &amp; more" in draw(page)
