"""Search test sets in one shape: documents, questions, and which documents answer which question."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

from cortex_ml.data.hub import dataset_file


@dataclass(frozen=True)
class Document:
    title: str
    text: str


@dataclass(frozen=True)
class RetrievalSet:
    name: str
    documents: dict[str, Document]
    questions: dict[str, str]
    qrels: dict[str, dict[str, int]]
    # Questions about the same documents, see `mean_interval`. Empty means every question stands alone.
    groups: dict[str, str] = field(default_factory=dict)
    types: dict[str, str] = field(default_factory=dict)
    # True: split documents into chunks as the app does. False: one text per document, as BEIR does.
    chunked: bool = False


def load_beir(name: str, repo: str, commit: str, qrels_commit: str, split: str = "test") -> RetrievalSet:
    """Test sets from BEIR. For evaluation only, see docs/data_licenses.md."""
    import pyarrow.parquet as pq

    def rows(part: str) -> list[dict]:
        return pq.read_table(dataset_file(repo, commit, f"{part}/{part}-00000-of-00001.parquet")).to_pylist()

    qrels: dict[str, dict[str, int]] = {}
    with dataset_file(f"{repo}-qrels", qrels_commit, f"{split}.tsv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            qrels.setdefault(row["query-id"], {})[row["corpus-id"]] = int(row["score"])
    documents = {str(r["_id"]): Document(r["title"] or "", r["text"]) for r in rows("corpus")}
    questions = {str(r["_id"]): r["text"] for r in rows("queries") if str(r["_id"]) in qrels}
    if missing := qrels.keys() - questions.keys():
        raise ValueError(f"{name}: {len(missing)} judged questions have no text")
    return RetrievalSet(name, documents, questions, qrels)


def read_jsonl(file: Path) -> list[dict]:
    with file.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def load_bench(name: str, folder: Path) -> RetrievalSet:
    """One split of CortexBench. Unanswerable questions have no right document, so they are left out."""
    documents = {d["id"]: Document(d["title"], d["text"]) for d in read_jsonl(folder / "documents.jsonl")}
    asked = [q for q in read_jsonl(folder / "questions.jsonl") if q["documents"]]
    for q in asked:
        if missing := set(q["documents"]) - documents.keys():
            raise ValueError(f"{name}: question {q['id']} needs unknown documents {sorted(missing)}")
    return RetrievalSet(
        name,
        documents,
        questions={q["id"]: q["text"] for q in asked},
        qrels={q["id"]: dict.fromkeys(q["documents"], 1) for q in asked},
        groups={q["id"]: q["thread"] for q in asked},
        types={q["id"]: q["type"] for q in asked},
        chunked=True,
    )
