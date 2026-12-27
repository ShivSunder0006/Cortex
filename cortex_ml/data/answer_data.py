"""Builds the examples CortexAnswer learns from: questions, passages, and where the answer stands.

    python -m cortex_ml.data.answer_data --config configs/answer_data.yaml

Three kinds of rows: a passage with the answer, a passage that only looks as if it had one (from SQuAD 2.0),
and a passage about something else that search found for the question. Anything found in a test set is left
out.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

import yaml

from cortex_ml.data.hub import dataset_file
from cortex_ml.data.leakage import load_test_content
from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.evaluate.answers import contains, words
from cortex_ml.retrieval.text import clean
from cortex_ml.train.common import write_report


def place(text: str, answer: str, near: int) -> int | None:
    """Where the answer starts after cleaning: the occurrence closest to the old place."""
    if not answer:
        return None
    found, at = [], text.find(answer)
    while at >= 0:
        found.append(at)
        at = text.find(answer, at + 1)
    return min(found, key=lambda i: abs(i - near), default=None)


def squad_rows(source: dict, file: str) -> list[dict]:
    import pyarrow.parquet as pq

    out = []
    for row in pq.read_table(dataset_file(source["repo"], source["commit"], file)).to_pylist():
        base = {
            "id": row["id"],
            "question": clean(row["question"]).strip(),
            "title": clean(row["title"].replace("_", " ")).strip(),
            "text": clean(row["context"]).strip(),
        }
        answers = [clean(a).strip() for a in row["answers"]["text"]]
        if not answers:
            out.append(base | {"kind": "unanswerable", "answers": [], "start": -1})
            continue
        start = place(base["text"], answers[0], row["answers"]["answer_start"][0])
        kind = "answer" if start is not None else "lost"
        out.append(base | {"kind": kind, "answers": answers, "start": -1 if start is None else start})
    return out


def other_passages(rows: list[dict], hard: Path, passages: Path, allowed: set[str]) -> list[dict]:
    """The first wrong passage that search found for each question, from the `allowed` sources only."""
    stored, pairs = read_jsonl(passages), read_jsonl(hard)
    origin: dict[int, set[str]] = {}
    for p in pairs:
        origin.setdefault(p["right"], set()).add(p["source"])
    usable = {i for i, sources in origin.items() if sources <= allowed}
    wrong = {p["question"]: [i for i in p["wrong"] if i in usable] for p in pairs if p["source"] == "squad"}
    out = []
    for row in rows:
        if row["kind"] != "answer":
            continue
        for i in wrong.get(row["question"], []):
            p = stored[i]
            if any(words(a) and contains(p["text"], a) for a in row["answers"]):
                continue
            out.append({"id": row["id"] + "-other", "question": row["question"], "title": p["title"],
                        "text": p["text"], "kind": "other", "answers": [], "start": -1})  # fmt: skip
            break
    return out


def split_titles(rows: list[dict], count: int, seed: int) -> set[str]:
    return set(random.Random(seed).sample(sorted({r["title"] for r in rows}), count))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    source = config["squad"]

    rows = squad_rows(source, source["train"])
    held_titles = split_titles(rows, config["held_titles"], config["seed"])
    test = load_test_content()
    print(f"checking against {', '.join(test.sets)}", flush=True)
    text_of = lambda r: (r["question"], r["text"])  # noqa: E731
    found = Counter(r["kind"] for r in rows)
    rows = [r for r in rows if r["kind"] != "lost" and len(words(r["question"])) >= 3]
    rows += other_passages(rows, Path(config["hard"]), Path(config["passages"]), set(config["others_from"]))
    rows, leaks = test.filter(rows, text_of)
    _, remaining = test.filter(rows, text_of)
    if remaining:
        raise SystemExit(f"{len(remaining)} examples from test sets are still in the training data")

    # Whole articles are held out. A training row must not show one of their passages either.
    held_ids = {
        r["id"].removesuffix("-other") for r in rows if r["kind"] != "other" and r["title"] in held_titles
    }
    held = [r for r in rows if r["id"].removesuffix("-other") in held_ids]
    train = [
        r for r in rows if r["id"].removesuffix("-other") not in held_ids and r["title"] not in held_titles
    ]
    for r in rows:
        if r["kind"] == "answer" and not r["text"].startswith(r["answers"][0], r["start"]):
            raise SystemExit(f"the answer of {r['id']} is not where it should be")
    validation = [r for r in squad_rows(source, source["validation"])]

    out = Path(config["out"])
    out.mkdir(parents=True, exist_ok=True)
    digests, counts = {}, {}
    for name, part in {"train": train, "held": held, "validation": validation}.items():
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in part)
        (out / f"{name}.jsonl").write_text(text, encoding="utf-8", newline="\n")
        digests[f"{name}.jsonl"] = hashlib.sha256(text.encode()).hexdigest()
        counts[name] = dict(Counter(r["kind"] for r in part))
        print(name, counts[name])
    write_report(
        Path(config["report"]), config, sha256=digests, rows=counts, squad_train=dict(found),
        found_in_a_test_set=dict(Counter(f"{x.test_set}, {x.kind}" for x in leaks)),
        checked_against=test.sets, remaining_leaks=len(remaining),
    )  # fmt: skip


if __name__ == "__main__":
    main()
