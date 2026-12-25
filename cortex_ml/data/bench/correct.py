"""Applies the corrections from the first review to one split of CortexBench.

    uv run python -m cortex_ml.data.bench.correct --raw runs/bench-raw --out runs/bench

The raw files are the ones the language model wrote on Kaggle. They stay as they are. Every changed document
has to pass the same checks again.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import yaml

from cortex_ml.data.bench.build import TOPICS, BenchDocument, load_plan, write_jsonl
from cortex_ml.data.bench.plan import Question
from cortex_ml.data.bench.write import problems, remove_placeholders
from cortex_ml.data.retrieval_sets import read_jsonl

VERSION = "0.2"


def correct_questions(raw: list[dict], planned: list[Question], corrections: dict) -> list[Question]:
    """Answers always come from the plan. Only the wording is taken from the raw file."""
    back = {i for group in corrections["planned_wording"] for i in group}
    wording = {q["id"]: q["text"] for q in raw}
    if set(wording) != {q.id for q in planned}:
        raise ValueError("the raw questions do not belong to this plan")
    wording = {i: t for i, t in wording.items() if i not in back} | corrections["questions"]
    return [replace(q, text=wording.get(q.id, q.text)) for q in planned]


def correct_documents(raw: list[dict], corrections: dict) -> list[BenchDocument]:
    out = []
    for row in raw:
        text = row["text"]
        if row["origin"] == "written":
            text = remove_placeholders(text)
        if row["id"] in corrections["documents"]:
            old, new = corrections["documents"][row["id"]]
            if text.count(old) != 1:
                raise ValueError(f"{row['id']} does not contain this text exactly once: {old}")
            text = text.replace(old, new)
        out.append(BenchDocument(**row | {"text": text}))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    corrections = yaml.safe_load((TOPICS / "corrections.yaml").read_text(encoding="utf-8"))
    splits = {split: load_plan(split) for split in ("dev", "test")}

    known = {x.id for planned, questions, _ in splits.values() for x in (*planned, *questions)}
    named = {i for group in corrections["planned_wording"] for i in group}
    named |= set(corrections["questions"]) | set(corrections["documents"])
    if named - known:
        raise SystemExit(f"Unknown IDs in corrections.yaml: {sorted(named - known)}")

    for split, (planned, plan_questions, _) in splits.items():
        raw, out = args.raw / split, args.out / split
        raw_questions, raw_documents = (
            read_jsonl(raw / "questions.jsonl"),
            read_jsonl(raw / "documents.jsonl"),
        )
        questions = correct_questions(raw_questions, plan_questions, corrections)
        documents = correct_documents(raw_documents, corrections)
        texts = {d.id: d.text for d in documents}
        failed = {p.id: found for p in planned if (found := problems(p, texts[p.id]))}
        if failed:
            raise SystemExit(f"Corrected documents fail the checks: {failed}")
        if len({q.text.lower() for q in questions}) != len(questions):
            raise SystemExit(f"Two questions in {split} have the same text.")
        changed = {
            "questions": sum(q.text != r["text"] for q, r in zip(questions, raw_questions, strict=True)),
            "documents": sum(d.text != r["text"] for d, r in zip(documents, raw_documents, strict=True)),
        }
        manifest = json.loads((raw / "manifest.json").read_text(encoding="utf-8"))
        manifest |= {"version": VERSION, "corrected": changed, "raw_sha256": manifest["sha256"]}
        out.mkdir(parents=True, exist_ok=True)
        manifest["sha256"] = {
            "documents.jsonl": write_jsonl(out / "documents.jsonl", documents),
            "questions.jsonl": write_jsonl(out / "questions.jsonl", questions),
        }
        text = json.dumps(manifest, indent=2) + "\n"
        (out / "manifest.json").write_text(text, encoding="utf-8", newline="\n")
        print(f"{split}: corrected {changed['questions']} questions and {changed['documents']} documents")


if __name__ == "__main__":
    main()
