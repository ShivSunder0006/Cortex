"""Answers the dev questions from the documents alone, in Python and in the app, and compares both.

    python -m cortex_ml.evaluate.app_answers reference --config configs/app_answers.yaml
    python -m cortex_ml.evaluate.app_answers app --config configs/app_answers.yaml --serial SERIAL

`reference` runs the model files with llama-server. `app` needs the debug app on a phone, which imports the
documents, makes the vectors, searches and answers with the code that people use. The rules are in the config.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np
import yaml

from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.device import Device
from cortex_ml.evaluate.answer_file import OPTIONS as ANSWER_OPTIONS
from cortex_ml.evaluate.answer_file import token_vectors
from cortex_ml.evaluate.search_files import OPTIONS as SEARCH_OPTIONS
from cortex_ml.evaluate.search_files import encode
from cortex_ml.evaluate.short_answers import average, score
from cortex_ml.evaluate.stats import paired_difference
from cortex_ml.generation.server import llama_server
from cortex_ml.generation.spans import answer_text, best_span, load_tokenizer, passage_text, windows
from cortex_ml.retrieval.dense import vector_search
from cortex_ml.retrieval.fusion import CANDIDATES, fuse
from cortex_ml.retrieval.keyword import KeywordIndex
from cortex_ml.retrieval.text import chunk, clean, embedding_text
from cortex_ml.train.common import write_report

SAVED = Path("runs/app_answers")
SHOWN = ("correct", "strict", "false_answer", "false_refusal")


def head_of(folder: Path) -> np.ndarray:
    from safetensors.numpy import load_file

    head = load_file(folder / "span_head.safetensors")
    return np.concatenate([head["weight"], head["bias"][:, None]], 1)


def read_library(config: dict) -> list[dict]:
    """For each question the passages that the search finds, and the best span in each."""
    folder = Path(config["bench"])
    documents, questions = read_jsonl(folder / "documents.jsonl"), read_jsonl(folder / "questions.jsonl")
    words = load_tokenizer(config["tokenizer"])
    pieces = [
        (d, c)
        for d in documents
        for c in chunk(clean(d["text"]), lambda t: len(words.encode(t, add_special_tokens=False).ids))
    ]
    searched = [embedding_text(d["title"], c) for d, c in pieces]
    asked = [q["text"] for q in questions]
    words.enable_truncation(512)
    with llama_server(Path(config["search"]), SEARCH_OPTIONS) as server:
        vectors = encode(server, words, [*searched, *asked])
    words.no_truncation()
    near = vector_search(vectors[len(pieces) :], vectors[: len(pieces)], range(len(pieces)), CANDIDATES)
    keywords = KeywordIndex(range(len(pieces)), searched)
    ranked = [
        fuse([keywords.search(q, CANDIDATES), n], config["passages"])
        for q, n in zip(asked, near, strict=True)
    ]

    pairs = [(q, i) for q, found in zip(asked, ranked, strict=True) for i in found]
    texts = [passage_text(pieces[i][0]["title"], pieces[i][1].text, pieces[i][0]["day"]) for _, i in pairs]
    parts = windows(words, [q for q, _ in pairs], texts)
    head = head_of(Path(config["model"]))
    with llama_server(Path(config["answer_with_words"]), ANSWER_OPTIONS) as server:
        flat = [w for p in parts for w in p]
        marks = (v @ head[:, :-1].T + head[:, -1] for v in token_vectors(server, flat))
        spans = iter([best_span(t, p, [next(marks) for _ in p]) for t, p in zip(texts, parts, strict=True)])
    rows = []
    for q, found in zip(questions, ranked, strict=True):
        sources = [
            {"document": d["id"], "day": d["day"], "text": c.text} for d, c in (pieces[i] for i in found)
        ]
        best = [next(spans) for _ in found]
        rows.append({"id": q["id"], "sources": sources, "spans": best})
    return rows


def reference(config: dict) -> None:
    rows = []
    for r in read_library(config):
        answer = answer_text(r["spans"], [s["day"] for s in r["sources"]], *config["limits"])
        scores = [s.score for s in r["spans"]]
        rows.append({"id": r["id"], "sources": r["sources"], "scores": scores, "answer": answer})
    save("reference", rows)


def save(name: str, rows: list[dict]) -> None:
    SAVED.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    (SAVED / f"{name}.jsonl").write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(rows)} answers in {SAVED / name}.jsonl")


def judge(rows: list[dict], questions: dict[str, dict]) -> dict[str, dict[str, float]]:
    sources = {r["id"]: r["sources"] for r in rows}
    values = score({r["id"]: r["answer"] for r in rows}, questions, sources)
    # How often all documents that are needed are among the passages.
    values["found"] = {
        name: float(set(q["documents"]) <= {s["document"] for s in sources[name]})
        for name, q in questions.items()
        if q["required"]
    }
    return values


def app(config: dict, serial: str | None, out: Path) -> None:
    folder, device = Path(config["bench"]), Device.pick(serial)
    documents, questions = read_jsonl(folder / "documents.jsonl"), read_jsonl(folder / "questions.jsonl")
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "library.json"
        content = {
            "documents": [{k: d[k] for k in ("title", "day", "text")} for d in documents],
            "questions": [q["text"] for q in questions],
        }
        file.write_text(json.dumps(content), encoding="utf-8")
        device.shell(f"rm -f /data/local/tmp/cortex/{file.name}")
        found = device.run_harness(
            timeout=1800, mode="library", library=device.push(file),
            model=device.push(Path(config["search"])),
            answer=device.push(Path(config["answer"])),
            head=device.push(Path(config["model"]) / "span_head.safetensors"),
        )  # fmt: skip
    rows = []
    for q, item in zip(questions, found["items"], strict=True):
        # The app numbers documents from 1 in the order of their import.
        owners = [documents[s["document"] - 1] for s in item["sources"]]
        sources = [
            {"document": d["id"], "day": s["day"], "text": s["text"]}
            for d, s in zip(owners, item["sources"], strict=True)
        ]
        rows.append({"id": q["id"], "sources": sources, "scores": item["scores"], "answer": item["answer"]})
    name = found["device"].lower().replace(" ", "-")
    save(name, rows)

    by_id = {q["id"]: q for q in questions}
    groups = {n: q["thread"] for n, q in by_id.items()}
    expected = read_jsonl(SAVED / "reference.jsonl")
    ours, theirs = judge(rows, by_id), judge(expected, by_id)
    changes = {k: vars(paired_difference(ours[k], theirs[k], groups)) for k in ("correct", "strict")}
    pairs = list(zip(rows, expected, strict=True))
    read = [[[s["text"] for s in r["sources"]] for r in pair] for pair in pairs]
    result = {
        "questions": len(rows), "passages_in_library": found["passages"],
        "same_passages": float(np.mean([a == b for a, b in read])),
        "same_answer": float(np.mean([a["answer"] == b["answer"] for a, b in pairs])),
        "python": {k: average(theirs[k]) for k in (*SHOWN, "found")},
        "app": {k: average(ours[k]) for k in (*SHOWN, "found")},
        "change": changes, "passed": changes["correct"]["mean"] >= -config["max_loss"],
        **{k: found[k] for k in ("import_ms", "vectors_ms", "search_ms", "answer_ms", "memory_end")},
    }  # fmt: skip
    print(json.dumps(result, indent=1))
    out.mkdir(parents=True, exist_ok=True)
    write_report(out / f"{name}.json", config, device=found["device"], chip=found["chip"], **result)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("action", choices=["reference", "app"])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--serial")
    parser.add_argument("--out", type=Path, default=Path("reports/app_answers"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    if args.action == "reference":
        reference(config)
    else:
        app(config, args.serial, args.out)


if __name__ == "__main__":
    main()
