"""Plain texts from many fields, for training a small search model to give the same vectors as its teacher.

    python -m cortex_ml.data.open_texts --config configs/open_texts.yaml

That kind of training needs no questions and no right answers. Every example is a short text, such as a title
or a sentence, and two passages. The files are very large, so only the start of each is read. Everything
that also appears in a test set is removed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import time
import urllib.request
import zlib
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

import yaml

from cortex_ml.data.leakage import TestContent, load_test_content
from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.retrieval.text import clean
from cortex_ml.train.common import write_report

CACHE = Path("data/hub")
MIN_WORDS, MAX_WORDS = 40, 200
CITATION = re.compile(r"\s*\[@[^\]]*\]|\{(?:[#.]|ref-type)[^{}]*\}|\^\\?\[?[\d,\s\u2013-]+\\?\]?\^")
# What is left of removed citations, and web addresses.
EMPTY = re.compile(r"\s*\([\s;,.]*\)|\s*\\?\[[\s;,\u2013-]*\\?\]|\^+(?=\s|$|[.,;)])|<https?://[^>]*>")
LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def download_start(repo: str, commit: str, file: str, megabytes: int) -> Path:
    """The first part of a file, at an exact commit."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError(f"{commit!r} is not a full commit ID")
    out = CACHE / repo.replace("/", "--") / commit[:12] / f"{file}.first-{megabytes}mb"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(
            f"https://huggingface.co/datasets/{repo}/resolve/{commit}/{file}",
            headers={"Range": f"bytes=0-{megabytes * 1_000_000 - 1}"},
        )
        partial = out.with_suffix(".partial")
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=60) as answer, partial.open("wb") as f:
                    if answer.status != 206:
                        raise SystemExit(f"{file}: the server sent the whole file instead of its start")
                    while block := answer.read(1 << 20):
                        f.write(block)
                break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(5 * (attempt + 1))
        partial.replace(out)
    return out


def read_start(path: Path) -> Iterator[dict]:
    """The complete lines of a compressed file that breaks off somewhere."""
    unpack, rest = zlib.decompressobj(31), b""
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            while block:
                *lines, rest = (rest + unpack.decompress(block)).split(b"\n")
                for line in lines:
                    if line.strip():
                        yield json.loads(line)
                block = unpack.unused_data
                if block:  # the file is made of several compressed parts
                    unpack = zlib.decompressobj(31)


def tidy(text: str) -> str:
    text = EMPTY.sub("", LINK.sub(r"\1", CITATION.sub("", text)))
    text = re.sub(r"\\(?=[^A-Za-z])", "", text)  # Markdown's backslashes, but not those of formulas
    return " ".join(clean(text.replace("*", "")).split())


def readable(text: str) -> bool:
    """Mostly words. Tables, formulas and lists of names are left out."""
    plain = sum(c.isascii() and (c.isalpha() or c == " ") for c in text)
    return plain >= 0.88 * len(text) and text.count(" ") < 0.25 * len(text)


def pieces(paragraphs: Iterable[str]) -> list[str]:
    """Passages of whole sentences with MIN_WORDS to MAX_WORDS words."""
    out = []
    for paragraph in paragraphs:
        words = 0
        current: list[str] = []
        for sentence in [*SENTENCE.split(tidy(paragraph)), None]:
            size = len(sentence.split()) if sentence else 0
            if current and (sentence is None or words + size > MAX_WORDS):
                passage = " ".join(current)
                if words >= MIN_WORDS and words <= MAX_WORDS and readable(passage):
                    out.append(passage)
                current, words = [], 0
            if sentence:
                current.append(sentence)
                words += size
    return out


def short_text(passage: str, title: str, rng: random.Random) -> str | None:
    if title and rng.random() < 0.5:
        return title
    good = [s for s in SENTENCE.split(passage) if 6 <= len(s.split()) <= 30]
    return rng.choice(good) if good else None


def allowed(row: dict, source: dict) -> bool:
    data = row["metadata"]
    license_ok = any(part in data["license"] for part in source["licenses"])
    return license_ok and all(data.get(key) == value for key, value in source.get("only", {}).items())


def examples(row: dict, source: dict, rng: random.Random) -> list[dict]:
    """Two passages and a short text each time. Sources with one passage per document pair them later."""
    title = tidy(row["metadata"].get("title", "")) if source.get("titles") else ""
    text = row["text"]
    found = pieces([text] if source.get("one_passage") else text.split("\n"))
    rng.shuffle(found)
    size = 1 if source.get("one_passage") else 2
    out = []
    for i in range(0, min(len(found), size * source["per_document"]) - size + 1, size):
        if question := short_text(found[i], title, rng):
            out.append(
                {"question": question, "title": title, "passages": found[i : i + size],
                 "credit": f"{row['metadata']['url']} | {row['metadata']['license']}"}
            )  # fmt: skip
    return out


def leaks(example: dict, test: TestContent) -> str | None:
    found = test.leak(example["question"], "")
    for passage in example["passages"]:
        found = found or test.leak("", passage)
    return found and f"{found.test_set}, {found.kind}"


def collect(name: str, source: dict, test: TestContent, seed: int) -> tuple[list[dict], Counter]:
    rng, counts = random.Random(f"{seed}-{name}"), Counter()
    kept: list[dict] = []
    seen: set[str] = set()
    share = -(-source["examples"] // len(source["files"]))
    for file in source["files"]:
        path = download_start(source["repo"], source["commit"], file, source["megabytes"])
        here: list[dict] = []
        for row in read_start(path):
            counts["documents"] += 1
            if allowed(row, source):
                here += examples(row, source, rng)
        rng.shuffle(here)
        taken = 0
        for example in here:
            if taken == share:
                break
            if any(p in seen for p in example["passages"]):
                counts["repeated"] += 1
            elif found := leaks(example, test):
                counts[f"found in {found}"] += 1
            else:
                seen.update(example["passages"])
                kept.append(example)
                taken += 1
        print(f"{name} {file}: {taken:,} of {len(here):,}", flush=True)
    return kept, counts


def write(sets: dict[str, list[dict]], out: Path, seed: int) -> dict[str, str]:
    """The same files as from hard_negatives.py, and where each passage comes from."""
    out.mkdir(parents=True, exist_ok=True)
    passages, credits, rows = [], [], []
    rng = random.Random(seed)
    for name, found in sets.items():
        first = len(passages)
        for e in found:
            places = range(len(passages), len(passages) + len(e["passages"]))
            passages += [{"title": e["title"], "text": p} for p in e["passages"]]
            credits += [{"source": name, "credit": e["credit"]}] * len(places)
            rows.append(
                {"question": e["question"], "source": name, "right": places[0], "wrong": [*places[1:]]}
            )
        for row in rows[-len(found) :] if found else []:
            while not row["wrong"] or row["wrong"][0] == row["right"]:
                row["wrong"] = [rng.randrange(first, len(passages))]
    digests = {}
    for file, lines in (("passages.jsonl", passages), ("hard.jsonl", rows), ("credits.jsonl", credits)):
        text = "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)
        (out / file).write_text(text, encoding="utf-8", newline="\n")
        digests[file] = hashlib.sha256(text.encode()).hexdigest()
    return digests


def remaining_leaks(folder: Path, test: TestContent) -> int:
    """Reads what was written and looks at every text again, instead of trusting the first check."""
    questions = {r["question"] for r in read_jsonl(folder / "hard.jsonl")}
    passages = {p["text"] for p in read_jsonl(folder / "passages.jsonl")}
    found = sum(test.leak(q, "") is not None for q in questions)
    return found + sum(test.leak("", p) is not None for p in passages)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("data/open"))
    parser.add_argument("--report", type=Path, default=Path("reports/data/open_texts.json"))
    parser.add_argument("--check-only", action="store_true", help="only check the written files again")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    test = load_test_content()
    if args.check_only:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        for file, digest in report["sha256"].items():
            if hashlib.sha256((args.out / file).read_bytes()).hexdigest() != digest:
                raise SystemExit(f"{file} is not the file in the report")
        report |= {"checked_against": test.sets, "remaining_leaks": remaining_leaks(args.out, test)}
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"{report['remaining_leaks']} texts from test sets")
        raise SystemExit(report["remaining_leaks"] > 0)
    sets, counts = {}, {}
    for name, source in config["sources"].items():
        sets[name], counted = collect(name, source, test, config["seed"])
        counts[name] = {"examples": len(sets[name]), **counted}
        print(name, counts[name], flush=True)
    digests = write(sets, args.out, config["seed"])
    left = remaining_leaks(args.out, test)
    write_report(args.report, config, checked_against=test.sets, remaining_leaks=left, sources=counts,
                 sha256=digests)  # fmt: skip
    if left:
        raise SystemExit(f"{left} texts from test sets are still in the training data")


if __name__ == "__main__":
    main()
