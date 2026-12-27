"""Turns the synthetic notes into examples for CortexAnswer, without the questions that are often wrong.

    python -m cortex_ml.data.answer_notes --config configs/answer_data_notes.yaml

A program planned every fact, so the place of the answer is known. Each question is paired with
- the notes that hold a planned value. For a question about today, a note with an older value counts too: read
  alone, it does answer the question, and the app compares the dates;
- notes from the same person's collection that do not hold it, as examples of "no answer".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from calendar import month_name
from collections import Counter
from datetime import date
from pathlib import Path

import yaml

from cortex_ml.data.leakage import load_test_content
from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.evaluate.answers import contains
from cortex_ml.generation.spans import passage_text
from cortex_ml.train.common import write_report

MONTHS = [*month_name][1:]
_DATE = re.compile(rf"\b(\d{{1,2}}) ({'|'.join(MONTHS)}) (\d{{4}})\b")
_ISO = re.compile(r"\b20\d\d-\d\d-\d\d\b")
_ADVICE = re.compile(r"\b(should|recommend|suggest|best|would|could|advice|ideal)\b", re.IGNORECASE)
_UNIT = re.compile(
    r" ?(?:%|(?:euros|percent|hours|minutes|seconds|days|weeks|months|years|kg|grams|liters|miles|km|"
    r"kilometers|meters|square meters|cm|mm|people|visitors|members|participants|degrees)\b(?: per \w+)?)"
)
_YEAR = re.compile(r",? 20\d\d\b")


def odd_dates(note: dict) -> bool:
    """The note repeats its own day as in our request, or tells of a day after it was written."""
    if _ISO.search(note["text"]):
        return True
    written = date.fromisoformat(note["day"])
    for day, month, year in _DATE.findall(note["text"]):
        try:
            if date(int(year), MONTHS.index(month) + 1, int(day)) > written:
                return True
        except ValueError:
            return True
    return False


def refused(question: dict, names: set[str]) -> str | None:
    """Why a question is left out. The rules follow the 51 questions read by hand."""
    text = question["text"]
    if not text.isascii():
        return "odd characters"
    if _ADVICE.search(text):
        return "asks for advice"
    if question["type"] == "single":
        value = question["required"][0][0]
        if not re.search(r"\d", value) and not names & set(value.split()):
            return "one loose word as answer"
    return None


def find_value(passage: str, spellings: list[str]) -> tuple[int, int] | None:
    """Where the value stands, with its unit or year if one follows."""
    for s in spellings:
        if m := re.search(rf"(?<![\w.,]){re.escape(s)}(?![\w]|[.,]\d)", passage, re.IGNORECASE):
            more = (_UNIT if s[0].isdigit() and s.replace(",", "").isdigit() else _YEAR).match(
                passage, m.end()
            )
            return m.start(), more.end() if more else m.end()
    return None


def note_rows(question: dict, notes: dict[str, dict], near: list[str], others: int, rng: random.Random):
    """Rows for one question. `near` are the usable notes of the same collection."""

    def row(note: dict, number: int, span: tuple[int, int] | None) -> dict:
        passage = passage_text(note["title"], note["text"], note["day"])
        shift = len(passage) - len(note["text"])
        return {
            "id": f"{question['id']}-{number}", "question": question["text"], "title": note["title"],
            "day": note["day"], "text": note["text"], "kind": "answer" if span else "other",
            "answers": [passage[slice(*span)]] if span else [], "start": span[0] - shift if span else -1,
        }  # fmt: skip

    def passage(name: str) -> str:
        return passage_text(notes[name]["title"], notes[name]["text"], notes[name]["day"])

    out, used = [], {*question["documents"], *question["other_time_documents"]}
    wanted = list(question["required"])
    for name in question["documents"]:
        if name not in near:
            continue
        spans = [s for g in wanted if (s := find_value(passage(name), g))]
        if spans:
            out.append(row(notes[name], len(out), spans[0]))
    for name in question["other_time_documents"]:
        if name not in near:
            continue
        span = None
        if question["type"] == "updated":
            span = find_value(passage(name), question["other_times"])
            if not span:
                continue
        out.append(row(notes[name], len(out), span))
    if question["required"] and not any(r["kind"] == "answer" for r in out):
        return []
    values = [s for g in question["required"] for s in g] + question["other_times"]
    free = [n for n in near if n not in used and not any(contains(passage(n), v) for v in values)]
    # Notes about the same thing are the hard ones. Their names begin the same, such as n004-1.
    same = [n for n in free if n[:-1] == question["id"].rpartition("-q")[0]]
    rest = [n for n in free if n not in same]
    picked = rng.sample(same, min(others - 1, len(same)))
    picked += rng.sample(rest, min(others - len(picked), len(rest)))
    return out + [row(notes[n], len(out) + i, None) for i, n in enumerate(picked)]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    folder, out = Path(config["notes"]), Path(config["out"])
    notes = {n["id"]: n for n in read_jsonl(folder / "notes.jsonl")}
    questions = read_jsonl(folder / "questions.jsonl")
    lists = json.loads((folder / "names.json").read_text(encoding="utf-8"))["names"]
    names = {n for key in ("first_names", "last_names", "company_words") for n in lists[key]}
    usable: dict[str, list[str]] = {}
    for n in notes.values():
        if not odd_dates(n):
            usable.setdefault(n["library"], []).append(n["id"])
    kept_notes = sum(map(len, usable.values()))
    libraries = sorted(usable)
    held = set(random.Random(config["seed"]).sample(libraries, config["held_libraries"]))

    rng, dropped, kinds = random.Random(config["seed"]), Counter(), Counter()
    parts: dict[str, list[dict]] = {"notes-train": [], "notes-held": []}
    for q in questions:
        why = refused(q, names)
        rows = [] if why else note_rows(q, notes, usable.get(q["library"], []), config["others"], rng)
        if not rows:
            dropped[why or "no usable note"] += 1
            continue
        kinds[q["type"]] += 1
        parts["notes-held" if q["library"] in held else "notes-train"] += rows

    test = load_test_content()
    digests, counts, leaks = {}, {}, 0
    for name, rows in parts.items():
        rows, found = test.filter(rows, lambda r: (r["question"], r["text"]))
        leaks += len(found)
        for r in rows:
            passage = passage_text(r["title"], r["text"], r["day"])
            place = len(passage) - len(r["text"]) + r["start"]
            if r["kind"] == "answer" and not passage.startswith(r["answers"][0], place):
                raise SystemExit(f"the answer of {r['id']} is not where it should be")
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        (out / f"{name}.jsonl").write_text(text, encoding="utf-8", newline="\n")
        digests[f"{name}.jsonl"] = hashlib.sha256(text.encode()).hexdigest()
        counts[name] = dict(Counter(r["kind"] for r in rows))
        print(name, counts[name])
    print(dict(kinds), dict(dropped), f"{kept_notes} of {len(notes)} notes usable")
    write_report(
        Path(config["report"]), config, sha256=digests, rows=counts, questions=dict(kinds),
        dropped=dict(dropped), notes={"all": len(notes), "usable": kept_notes},
        found_in_a_test_set=leaks, checked_against=test.sets, remaining_leaks=0,
    )  # fmt: skip


if __name__ == "__main__":
    main()
