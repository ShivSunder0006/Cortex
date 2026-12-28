import random

from cortex_ml.evaluate.page_reader import checked_text, errors, exact_parts, hits, letters, shared


def slow_errors(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def test_errors_are_the_edit_distance():
    rng = random.Random(0)
    for _ in range(300):
        a, b = ("".join(rng.choices("abc", k=rng.randrange(90))) for _ in range(2))
        assert errors(a, b) == slow_errors(a, b)


def test_spaces_do_not_count_but_letters_do():
    assert letters("a b\n c") == "abc"
    assert shared("abcdefgh", "xxabcdefyy") == 2
    assert shared("abc", "abc") == 0


def test_the_checked_text_follows_the_order_of_the_page():
    def part(order, top, **text):
        return {"order": order, "poly": [0, top, 9, top, 9, top + 5, 0, top + 5], **text}

    item = {"layout_dets": [
        part("1", 50, html="<table><tr><td>a</td><td>b &amp; c</td></tr></table>"),
        part(None, 900, text="page 7"),
        part("0", 100, text="first"),
        part(None, 2, text="header"),
        part("2", 300),
    ]}  # fmt: skip
    assert checked_text(item).split() == ["header", "first", "a", "b", "&", "c", "page", "7"]


def test_table_rows_and_formulas_must_be_exact():
    page = {"transcript": [
        {"kind": "table", "cells": [["Oak", "4"], ["Glue", "1"]], "text": ""},
        {"kind": "formula", "text": "a = b"},
    ]}  # fmt: skip
    assert exact_parts(page, "Oak 4\nGlue 7\nso a=b") == {
        "table_rows": 2, "table_rows_right": 1, "formulas": 1, "formulas_right": 1,
    }  # fmt: skip


def test_a_page_that_was_not_found_is_a_miss():
    rows = [{"read": [{"both": 5}, {"both": None}]}, {"read": [{"both": 6}, {"both": 1}]}]
    assert hits(rows, "read", "both", 5) == 2
