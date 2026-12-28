"""Compares ways to search for questions in Devanagari with a search model that knows English only.

    python -m cortex_ml.evaluate.hindi_search --config configs/hindi_search.yaml

The rules are in the config.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

import yaml

from cortex_ml.data.hub import dataset_file
from cortex_ml.evaluate.search_files import OPTIONS, encode
from cortex_ml.evaluate.stats import paired_difference
from cortex_ml.generation.server import llama_server
from cortex_ml.generation.spans import load_tokenizer
from cortex_ml.retrieval.dense import vector_search
from cortex_ml.retrieval.fusion import CANDIDATES, fuse
from cortex_ml.retrieval.keyword import KeywordIndex
from cortex_ml.retrieval.text import chunk, clean
from cortex_ml.train.common import write_report


def keywords_first(keywords: list[int], near: list[int]) -> list[int]:
    return list(dict.fromkeys([*keywords, *near]))


WAYS: dict[str, Callable[[list[int], list[int]], list[int]]] = {
    "both": lambda k, v: fuse([k, v], 2 * CANDIDATES),
    "keywords": lambda k, v: k,
    "keywords_first": keywords_first,
}


def load(repo: str, commit: str, language: str) -> tuple[list[str], list[tuple[str, int]]]:
    """Paragraphs, and questions with the number of their paragraph."""
    import pyarrow.parquet as pq

    file = dataset_file(repo, commit, f"xquad.{language}/validation-00000-of-00001.parquet")
    rows = pq.read_table(file).to_pylist()
    paragraphs = list(dict.fromkeys(r["context"] for r in rows))
    number = {p: i for i, p in enumerate(paragraphs)}
    return paragraphs, [(r["question"], number[r["context"]]) for r in rows]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("reports/retrieval/hindi_search.json"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    hindi, questions = load(config["repo"], config["commit"], "hi")
    english, twins = load(config["repo"], config["commit"], "en")
    if [n for _, n in questions] != [n for _, n in twins] or len(hindi) != len(english):
        raise ValueError("the two languages do not have the same order")
    words = load_tokenizer(config["tokenizer"])

    def pieces(paragraphs: list[str]) -> list[tuple[int, str]]:
        def count(text: str) -> int:
            return len(words.encode(text, add_special_tokens=False).ids)

        return [(i, c.text) for i, p in enumerate(paragraphs) for c in chunk(clean(p), count)]

    parts = {"hindi": pieces(hindi), "english": pieces(english)}
    asked = [q for q, _ in questions]
    texts = [t for part in parts.values() for _, t in part]
    words.enable_truncation(512)
    with llama_server(Path(config["search"]), OPTIONS) as server:
        vectors = encode(server, words, [*texts, *asked])
    split = len(parts["hindi"])
    places = {"hindi": range(split), "english": range(split, len(texts)), "mixed": range(len(texts))}
    owners = [i for part in parts.values() for i, _ in part]
    result, groups = {}, {str(i): str(n) for i, (_, n) in enumerate(questions)}
    for library, where in places.items():
        ids = list(where)
        index = KeywordIndex(ids, [texts[i] for i in ids])
        near = vector_search(vectors[len(texts) :], vectors[ids], ids, CANDIDATES)
        found = {way: ({}, {}) for way in WAYS}
        for i, ((question, right), close) in enumerate(zip(questions, near, strict=True)):
            keywords = index.search(question, CANDIDATES)
            for way, join in WAYS.items():
                order = list(dict.fromkeys(owners[c] for c in join(keywords, close)))
                for k, limit in enumerate((1, 5)):
                    found[way][k][str(i)] = float(right in order[:limit])
        result[library] = {}
        for way, (one, five) in found.items():
            change = paired_difference(five, found["both"][1], groups)
            result[library][way] = {
                "hit@1": sum(one.values()) / len(one),
                "hit@5": sum(five.values()) / len(five),
                "hit@5_change": vars(change),
            }
            row = result[library][way]
            print(f"{library:8} {way:15} hit@1 {row['hit@1']:.1%} hit@5 {row['hit@5']:.1%}  {change}")
    passed = [
        way
        for way in ("keywords", "keywords_first")
        if result["hindi"][way]["hit@5_change"]["low"] > 0
        and result["english"][way]["hit@5_change"]["mean"] >= -0.02
    ]
    print("passed:", passed)
    write_report(args.out, config, questions=len(questions), libraries=result, passed=passed)


if __name__ == "__main__":
    main()
