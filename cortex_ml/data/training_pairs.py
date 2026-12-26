"""Builds the question and passage pairs that search models are trained on.

    uv run --extra data python -m cortex_ml.data.training_pairs --config configs/training_pairs.yaml

Duplicates and anything found in a test set are removed. The manifest in reports/data/ records what was
removed and the hash of the result, so a training run can name the exact data it used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from cortex_ml.data.forum import read_site
from cortex_ml.data.hub import dataset_file
from cortex_ml.data.leakage import load_test_content
from cortex_ml.evaluate.answers import words
from cortex_ml.retrieval.text import clean
from cortex_ml.train.common import write_report

MIN_QUESTION_WORDS, MIN_PASSAGE_WORDS = 3, 15


@dataclass(frozen=True)
class Pair:
    question: str
    title: str
    text: str
    source: str
    credit: str = ""  # where the text comes from and who wrote it, if the license asks for it


def squad(source: dict) -> Iterator[Pair]:
    """Only questions the paragraph can answer. The others do not have a right passage."""
    import pyarrow.parquet as pq

    columns = ["title", "context", "question", "answers"]
    for file in source["files"]:
        table = pq.read_table(dataset_file(source["repo"], source["commit"], file), columns=columns)
        for row in table.to_pylist():
            if row["answers"]["text"]:
                yield Pair(row["question"], row["title"].replace("_", " "), row["context"], "squad")


def hotpot(source: dict) -> Iterator[Pair]:
    """Each question needs two articles, which gives two pairs."""
    import pyarrow.parquet as pq

    columns = ["question", "supporting_facts", "context"]
    for file in source["files"]:
        reader = pq.ParquetFile(dataset_file(source["repo"], source["commit"], file))
        # Row by row group, because the whole file with its distractors is large.
        for batch in reader.iter_batches(batch_size=2048, columns=columns):
            for row in batch.to_pylist():
                articles = dict(zip(row["context"]["title"], row["context"]["sentences"], strict=True))
                for title in dict.fromkeys(row["supporting_facts"]["title"]):
                    if title in articles:
                        yield Pair(row["question"], title, "".join(articles[title]), "hotpot")


def forum(source: dict) -> Iterator[Pair]:
    """Questions and their best answers from Stack Exchange, the same number at most from every site."""
    for file in source["files"]:
        path = dataset_file(source["repo"], source["commit"], file)
        for found in read_site(path, source["per_site"], source["min_score"], source["max_words"]):
            yield Pair(found.question, "", found.answer, "forum", found.credit)


LOADERS: dict[str, Callable[[dict], Iterator[Pair]]] = {"squad": squad, "hotpot": hotpot, "forum": forum}


def tidy(pairs: Iterable[Pair]) -> tuple[list[Pair], Counter[str]]:
    """Cleans texts like the app does, and drops empty, tiny and repeated examples."""
    kept, dropped, seen = [], Counter(), set()
    for p in pairs:
        p = Pair(clean(p.question).strip(), clean(p.title).strip(), clean(p.text).strip(), p.source, p.credit)
        question, passage = words(p.question), words(p.text)
        key = hashlib.sha256(f"{' '.join(question)}\n{' '.join(passage)}".encode()).digest()
        if len(question) < MIN_QUESTION_WORDS or len(passage) < MIN_PASSAGE_WORDS:
            dropped["too short"] += 1
        elif key in seen:
            dropped["duplicate"] += 1
        else:
            seen.add(key)
            kept.append(p)
    return kept, dropped


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("data/train/pairs.jsonl"))
    parser.add_argument("--report", type=Path, default=Path("reports/data/pairs.json"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))

    test = load_test_content()
    print(f"checking against {', '.join(test.sets)}", flush=True)
    everything: list[Pair] = []
    sources = {}
    for name, source in config["sources"].items():
        loaded, dropped = tidy(LOADERS[name](source))
        kept, leaks = test.filter(loaded)
        by_set = Counter(f"{leak.test_set}, {leak.kind}" for leak in leaks)
        sources[name] = {"kept": len(kept), "dropped": dict(dropped), "found in a test set": dict(by_set)}
        print(name, sources[name], flush=True)
        for leak in leaks[:3] + leaks[-3:]:
            print(f"  {leak.test_set} ({leak.kind}): {leak.text[:140]}")
        everything += kept

    # Check again what is about to be written, instead of trusting the filter's bookkeeping.
    _, remaining = test.filter(everything)
    if remaining:
        raise SystemExit(f"{len(remaining)} examples from test sets are still in the training data")
    rows = ({k: v for k, v in asdict(p).items() if v or k != "credit"} for p in everything)
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    write_report(
        args.report,
        config,
        pairs=len(everything),
        sha256=hashlib.sha256(text.encode()).hexdigest(),
        checked_against=test.sets,
        remaining_leaks=len(remaining),
        sources=sources,
    )
    print(f"{len(everything):,} pairs in {args.out}")


if __name__ == "__main__":
    main()
