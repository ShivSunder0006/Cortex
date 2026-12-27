import gzip
import json
import random

import pytest

from cortex_ml.data import open_texts
from cortex_ml.data.leakage import TestContent
from cortex_ml.data.open_texts import (
    collect,
    download_start,
    pieces,
    read_start,
    remaining_leaks,
    tidy,
    write,
)
from cortex_ml.data.retrieval_sets import read_jsonl

BY = "Creative Commons - Attribution - https://creativecommons.org/licenses/by/4.0/"
FIELDS = ["cells", "rivers", "bridges", "markets", "engines", "whales", "poems", "taxes"]


def paragraph(topic: str, start: int) -> str:
    return " ".join(
        f"The study of {topic} in year {i} shows how {topic} change with season {i}."
        for i in range(start, start + 5)
    )


def test_citations_and_links_disappear():
    raw = (
        r"RNA is stored \[[@CR1], [@CR2]--[@CR4]\] in Sect. [3](#Sec6){ref-type=\"sec\"} of *Marsilea* [@b1]."
    )
    raw += r" It is \~5."
    assert tidy(raw) == "RNA is stored in Sect. 3 of Marsilea. It is ~5."
    assert tidy("Shown before (;;) and (). A value^^.") == "Shown before and. A value."
    assert tidy(r"spin $\frac{1}{2}$") == r"spin $\frac{1}{2}$"


def test_passages_are_whole_sentences_of_the_right_length():
    found = pieces([paragraph("cells", 1), "Too short.", "1.2 3.4 5.6 " * 60])
    assert found == [paragraph("cells", 1)]
    long = " ".join(paragraph("cells", i) for i in range(0, 50, 5))
    assert len(pieces([long])) > 1
    assert all(40 <= len(p.split()) <= 200 and p.endswith(".") for p in pieces([long]))


def test_a_broken_off_file_gives_its_complete_lines(tmp_path):
    lines = [json.dumps({"n": i, "x": random.Random(i).random()}) + "\n" for i in range(5000)]
    whole = gzip.compress("".join(lines[:2500]).encode()) + gzip.compress("".join(lines[2500:]).encode())
    (tmp_path / "a").write_bytes(whole)
    assert [r["n"] for r in read_start(tmp_path / "a")] == list(range(5000))
    (tmp_path / "b").write_bytes(whole[: len(whole) * 3 // 4])
    some = [r["n"] for r in read_start(tmp_path / "b")]
    assert 2500 < len(some) < 5000 and some == list(range(len(some)))


def test_only_allowed_and_unseen_texts_are_kept(tmp_path, monkeypatch):
    rows = [
        {"text": f"{paragraph(f, 10)}\n{paragraph(f, 30)}",
         "metadata": {"license": BY if f != "taxes" else "all rights reserved", "url": f"u/{f}", "title": f}}
        for f in FIELDS
    ]  # fmt: skip
    file = tmp_path / "x.gz"
    file.write_bytes(gzip.compress("".join(json.dumps(r) + "\n" for r in rows).encode()))
    monkeypatch.setattr(open_texts, "download_start", lambda *_: file)
    test = TestContent()
    test.add("exam", ["what is this about"], [paragraph("whales", 30)])
    source = {"repo": "r", "commit": "c", "files": ["x.gz"], "megabytes": 1, "examples": 50,
              "licenses": ["/licenses/by/"], "titles": True, "per_document": 1}  # fmt: skip
    kept, counts = collect("s", source, test, 1)
    assert {e["title"] for e in kept} == set(FIELDS) - {"taxes", "whales"}
    assert counts["found in exam, passage"] == 1

    single = [e | {"passages": e["passages"][:1]} for e in kept]
    write({"two": kept, "one": single}, tmp_path / "out", 1)
    assert remaining_leaks(tmp_path / "out", test) == 0
    test.add("other", [], [paragraph("rivers", 30)])
    assert remaining_leaks(tmp_path / "out", test) == 1
    passages, credits = (read_jsonl(tmp_path / "out" / f"{n}.jsonl") for n in ("passages", "credits"))
    assert len(passages) == len(credits) == 18
    for row in read_jsonl(tmp_path / "out" / "hard.jsonl"):
        assert row["right"] != row["wrong"][0]
        same = [credits[row["right"]], credits[row["wrong"][0]]]
        assert (same[0] == same[1]) == (row["source"] == "two")


def test_a_branch_name_is_refused():
    with pytest.raises(ValueError):
        download_start("a/b", "main", "x", 1)
