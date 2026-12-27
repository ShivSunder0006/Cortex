import json

from cortex_ml.data.join_sets import join, join_part
from cortex_ml.data.retrieval_sets import read_jsonl


def test_rows_still_name_the_same_passages(tmp_path):
    for name in ("one", "two"):
        folder = tmp_path / name
        folder.mkdir()
        texts = [{"title": "", "text": f"{name} {i}"} for i in range(3)]
        row = {"question": name, "source": name, "right": 1, "wrong": [2, 0]}
        (folder / "passages.jsonl").write_text("".join(json.dumps(t) + "\n" for t in texts), encoding="utf-8")
        (folder / "hard.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert join([tmp_path / "one", tmp_path / "two"], tmp_path / "out") == {"one": 1, "two": 1}
    passages = read_jsonl(tmp_path / "out" / "passages.jsonl")
    for row in read_jsonl(tmp_path / "out" / "hard.jsonl"):
        texts = [passages[i]["text"] for i in (row["right"], *row["wrong"])]
        assert texts == [f"{row['source']} {i}" for i in (1, 2, 0)]


def test_a_part_keeps_its_passages_and_drops_the_others(tmp_path):
    folder = tmp_path / "all"
    folder.mkdir()
    texts = [{"title": "", "text": f"text {i}"} for i in range(20)]
    rows = [
        {"question": f"{i}", "source": "a" if i < 8 else "b", "right": i, "wrong": [i + 1, i + 2]}
        for i in range(10)
    ]
    for name, lines in (("passages", texts), ("hard", rows)):
        text = "".join(json.dumps(line) + "\n" for line in lines)
        (folder / f"{name}.jsonl").write_text(text, encoding="utf-8")
    assert join_part([folder, folder], tmp_path / "out", {"a": 3}, 1, 5) == {"a": 6, "b": 4}
    kept, passages = (read_jsonl(tmp_path / "out" / f"{n}.jsonl") for n in ("hard", "passages"))
    for row in kept:
        i = int(row["question"])
        assert [passages[p]["text"] for p in (row["right"], *row["wrong"])] == [f"text {i}", f"text {i + 1}"]
    assert {i for r in kept for i in (r["right"], *r["wrong"])} == set(range(len(passages)))
