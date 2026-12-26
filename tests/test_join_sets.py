import json

from cortex_ml.data.join_sets import join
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
