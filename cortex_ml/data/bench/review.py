"""Makes one HTML page for checking test questions by hand, and turns the verdicts into a report.

    uv run python -m cortex_ml.data.bench.review page   --bench runs/bench/test --out runs/review.html
    uv run python -m cortex_ml.data.bench.review report --bench runs/bench/test --verdicts verdicts.json

The page works offline and keeps verdicts in the browser until they are saved to a file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

from cortex_ml.data.bench.write import remove_placeholders
from cortex_ml.data.retrieval_sets import read_jsonl

TEMPLATE = Path(__file__).with_name("review.html")
SEED = 0


def sample(questions: list[dict], count: int) -> list[dict]:
    """Takes the same share of every question type, in a mixed order that never changes."""
    rng = random.Random(SEED)
    by_type: dict[str, list[dict]] = {}
    for q in questions:
        by_type.setdefault(q["type"], []).append(q)
    chosen = []
    for group in by_type.values():
        rng.shuffle(group)
        chosen += group[: round(count * len(group) / len(questions))]
    rng.shuffle(chosen)
    return chosen


def bench_hash(folder: Path) -> str:
    return hashlib.sha256((folder / "questions.jsonl").read_bytes()).hexdigest()[:16]


def changed_since(folder: Path, before: Path) -> list[dict]:
    """Questions whose wording, answer or source documents differ from an earlier version."""
    old_questions = {q["id"]: q for q in read_jsonl(before / "questions.jsonl")}
    old_texts = {d["id"]: remove_placeholders(d["text"]) for d in read_jsonl(before / "documents.jsonl")}
    texts = {d["id"]: remove_placeholders(d["text"]) for d in read_jsonl(folder / "documents.jsonl")}
    return [
        q
        for q in read_jsonl(folder / "questions.jsonl")
        if any(q[k] != old_questions[q["id"]][k] for k in ("text", "required"))
        or any(texts[d] != old_texts[d] for d in q["documents"] + q["other_time_documents"])
    ]


def make_page(folder: Path, count: int, before: Path | None = None) -> str:
    documents = {d["id"]: d for d in read_jsonl(folder / "documents.jsonl")}
    items = []
    chosen = (
        changed_since(folder, before) if before else sample(read_jsonl(folder / "questions.jsonl"), count)
    )
    for q in chosen:
        # Without an answer there is no document to show, so show everything written about the topic.
        shown = q["documents"] + q["other_time_documents"]
        if not shown:
            library = [d for d in documents.values() if d["origin"] == "written"]
            shown = [d["id"] for d in library if q["thread"].lower() in f"{d['title']} {d['text']}".lower()]
        fields = ("id", "type", "text", "asked_on", "required", "other_times", "documents")
        texts = [{k: documents[i][k] for k in ("id", "title", "day", "text")} for i in shown]
        items.append({k: q[k] for k in fields} | {"shown": texts})
    data = json.dumps({"bench": bench_hash(folder), "items": items}, ensure_ascii=False)
    # "</script>" inside a document would end the script early.
    return TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", data.replace("</", "<\\/"))


def make_report(folder: Path, reviews: list[tuple[Path, dict]]) -> dict:
    """`reviews` are (reviewed version, verdicts), oldest first. A verdict on a question that changed after
    it was reviewed does not count."""
    known = {q["id"]: q for q in read_jsonl(folder / "questions.jsonl")}
    checked = {}
    for reviewed, verdicts in reviews:
        if verdicts["bench"] != bench_hash(reviewed):
            raise SystemExit("These verdicts belong to another version of the questions.")
        changed = {q["id"] for q in changed_since(folder, reviewed)}
        checked |= {i: v for i, v in verdicts["verdicts"].items() if i in known and i not in changed}
    return {
        "bench": bench_hash(folder),
        "reviewed": len(checked),
        "good": sum(v["verdict"] == "good" for v in checked.values()),
        "by_type": dict(Counter(known[i]["type"] for i in checked)),
        "problems": [{"id": i, "note": v["note"]} for i, v in checked.items() if v["verdict"] == "bad"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("action", choices=["page", "report"])
    parser.add_argument("--bench", type=Path, required=True)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument(
        "--changed-since", type=Path, help="show only questions that differ from this version"
    )
    parser.add_argument("--verdicts", type=Path, nargs="+", help="oldest first")
    parser.add_argument(
        "--reviewed", type=Path, nargs="+", help="the version each verdicts file belongs to, if not --bench"
    )
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.action == "page":
        out = args.out or Path("runs/review.html")
        out.write_text(make_page(args.bench, args.count, args.changed_since), encoding="utf-8", newline="\n")
    else:
        if not args.verdicts:
            parser.error("report needs --verdicts")
        out = args.out or Path("reports/bench_review.json")
        files = [json.loads(f.read_text(encoding="utf-8")) for f in args.verdicts]
        reviewed = args.reviewed or [args.bench] * len(files)
        report = make_report(args.bench, list(zip(reviewed, files, strict=True)))
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{report['good']} of {report['reviewed']} questions are good")
    print(out)


if __name__ == "__main__":
    main()
