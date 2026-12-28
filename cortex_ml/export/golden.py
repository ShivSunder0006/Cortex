"""Writes files that compare the app's Kotlin code with the Python reference.

    python -m cortex_ml.export.golden                    # small files for every test run, in the repository
    python -m cortex_ml.export.golden --tokens runs/golden/tokens.jsonl  # 10,000 texts for a phone, not in it

Positions are Kotlin positions (UTF-16 units). The random texts mix ordinary words with
characters that programming languages treat differently.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import unicodedata
from collections.abc import Callable
from itertools import islice, pairwise
from pathlib import Path

import numpy as np

from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.evaluate.answers import words
from cortex_ml.generation.spans import (
    Window,
    answer_text,
    best_span,
    load_tokenizer,
    passage_text,
    windows,
)
from cortex_ml.retrieval.dense import vector_search
from cortex_ml.retrieval.fusion import join
from cortex_ml.retrieval.keyword import KeywordIndex, fts_query
from cortex_ml.retrieval.text import CHUNKER_VERSION, chunk, clean, embedding_text

FOLDER = Path("fixtures/golden")
WORDS = """
The a an kiln Glaze firing at 1,300 1,234,567 12,34 3.5 2026-03-01 10:30 budget mr Mr.
Dr. J. Fig. No. pp. e.g. i.e. St. U.S. don't cost-benefit C++ x_1 café cafe\u0301
naïve Straße ΣΑΣ İstanbul Ærø ﬁne Ⅳ ² ½ ٣ १२ किताब दिल्ली में नमस्ते 中文 日本語。 한국어 👩‍💻 🔥
e\u0301\u0323 [SEP] [CLS] <|endoftext|> `code` a/b no. vol. vs. Prof.
""".split()  # noqa: SIM905
MARKS = [".", ". ", "! ", "? ", "?! ", "... ", '." ', ".) ", ".\u201d ", ".\u2019 ", ", ", ".]", "\n. ", "_"]
SPACES = [
    " ",
    "  ",
    "\t",
    "\u00a0",
    "\u2003",
    "\u3000",
    "\u2028",
    "\x85",
    "\x1f",
    "\u200b",
    "\u00ad",
    "\ufeff",
]
STARTS = [
    "# ",
    "## ",
    "###### ",
    "####### ",
    "#",
    "- ",
    "* ",
    "+ ",
    "\u2022 ",
    "1. ",
    "12) ",
    "१. ",
    "1.",
    "-",
]
LINES = ["\n", "\n", "\n\n", "\n\n\n\n", "\r\n", "\r", "\r\n\r\n", "\n```\n", "\n  ```py\n", "\n    ", "\n\t"]


def odd_text(rng: random.Random, pieces: int) -> str:
    out = []
    for _ in range(pieces):
        roll = rng.random()
        out.append(rng.choice(WORDS))
        if roll < 0.72:
            out.append(" ")
        elif roll < 0.84:
            out.append(rng.choice(MARKS))
        elif roll < 0.91:
            out.append(rng.choice(SPACES))
        else:
            out.append(rng.choice(LINES))
            if rng.random() < 0.5:
                out.append(rng.choice(STARTS))
    return "".join(out)


def utf16(text: str) -> list[int]:
    """Kotlin's position for each Python position."""
    at = [0]
    for c in text:
        at.append(at[-1] + (2 if ord(c) > 0xFFFF else 1))
    return at


def quarter(text: str) -> int:
    """Stands in for the tokenizer: one token per four characters."""
    return (len(text) + 3) // 4


def chunk_case(title: str, document: str, count: Callable[[str], int], limits: tuple[int, int]) -> dict:
    at = utf16(document)
    pieces = chunk(document, count, *limits)
    return {
        "title": title, "document": document, "max": limits[0], "overlap": limits[1],
        "chunks": [[at[c.start], at[c.end], c.heading] for c in pieces],
        "search": [embedding_text(title, c) for c in pieces],
    }  # fmt: skip


def character_ranges() -> dict[str, list[list[int]]]:
    rules = {
        "space": str.isspace,
        "word": lambda c: c == "_" or c.isalnum(),
        "letter": str.isalpha,
        "decimal": str.isdecimal,
        "lower": lambda c: unicodedata.category(c) == "Ll",
        "unknown": lambda c: unicodedata.category(c) == "Cn",
    }
    out = {}
    for name, rule in rules.items():
        ranges: list[list[int]] = []
        for i in range(sys.maxunicode + 1):
            if 0xD800 <= i < 0xE000 or not rule(chr(i)):
                continue
            if ranges and ranges[-1][1] == i - 1:
                ranges[-1][1] = i
            else:
                ranges.append([i, i])
        out[name] = ranges
    return out


def span_case(rng: random.Random) -> dict:
    """Pieces are single words with the space before them, as in the real tokenizer. Marks fit FP32."""
    passage = " ".join(rng.choice([*WORDS, "।", "...", "-"]) for _ in range(rng.choice([1, 5, 40, 420, 900])))
    borders = [0, *(i for i, c in enumerate(passage) if c == " "), len(passage)]
    offsets = [(a, b) for a, b in pairwise(borders)]
    question = [rng.randint(10, 99) for _ in range(rng.choice([1, 8, 64, 80]))]
    ids = [rng.randint(100, 999) for _ in offsets]

    class Fake:  # gives `windows` the pieces from above
        def token_to_id(self, name):
            return {"[CLS]": 1, "[SEP]": 2}[name]

        def encode_batch(self, texts, add_special_tokens):
            piece = type("Encoding", (), {})()
            piece.ids, piece.offsets = (question, []) if texts == ["q"] else (ids, offsets)
            return [piece]

    parts: list[Window] = windows(Fake(), ["q"], ["p"])[0]
    marks = [[rng.randint(-160, 160) / 16 for _ in range(2 * len(p.ids))] for p in parts]
    span = best_span(passage, parts, [np.array(m, dtype=np.float32).reshape(-1, 2) for m in marks])
    at = utf16(passage)
    return {
        "passage": passage, "question_ids": question, "passage_ids": ids,
        "offsets": [[at[a], at[b]] for a, b in offsets],
        "windows": [[p.first, p.ids] for p in parts], "marks": marks,
        "span": [span.text, span.score] if span.text else None,
    }  # fmt: skip


def choice_case(rng: random.Random) -> dict:
    from cortex_ml.generation.spans import Span

    n = rng.randint(1, 5)
    answers = ["1,200 euros", "1200 Euros", "the kiln", "Kiln", "March 3", "42"]
    spans = [Span(rng.choice(answers), rng.randint(-24, 8) / 2) for _ in range(n)]
    days = [rng.choice(["", "2026-01-05", "2026-03-01", "2025-12-31"]) for _ in range(n)]
    least, margin = rng.choice([-7, -3, 0]), rng.choice([0, 1, 4])
    return {
        "spans": [[s.text, s.score] for s in spans], "days": days, "least": least, "margin": margin,
        "answer": answer_text(spans, days, least, margin),
    }  # fmt: skip


def search_file() -> dict:
    """A small library with vectors, and what the reference finds in it.

    Some vectors are equal, so that the order of ties matters. The last documents get deleted first.
    """
    rng = random.Random(37)
    more = """clay pot garden bread flour invoice train ticket meeting roof paint oven
    पानी किताबें दलील दिल मिट्टी घर firing fired pots gardens baked baking"""
    vocabulary = [*WORDS, *more.split()]

    def text(words: int) -> str:
        return clean(" ".join(rng.choice([*vocabulary, "# Kiln\n\n", "\n\n"]) for _ in range(words)))

    def vector() -> list[float]:
        v = np.array([rng.gauss(0, 1) for _ in range(16)])
        return [round(float(x), 4) for x in v / np.linalg.norm(v)]

    kinds = ["note", "text", "markdown", "pdf", "web"]
    shared = [vector() for _ in range(3)]
    documents = []
    for _ in range(64):
        title, body = rng.choice(["", "Glaze log", "Bread", "दिल्ली"]), text(rng.choice([8, 40, 160])) or "x"
        pieces = chunk(body, quarter, 64, 16)
        documents.append({
            "title": title, "text": body, "kind": rng.choice(kinds), "captured_at": rng.randint(1, 1000),
            "search": [embedding_text(title, c) for c in pieces],
            "vectors": [rng.choice(shared) if rng.random() < 0.35 else vector() for _ in pieces],
        })  # fmt: skip
    kept = documents[:60]
    owner = [d for d in kept for _ in d["search"]]
    index = KeywordIndex(range(len(owner)), [t for d in kept for t in d["search"]])
    vectors = np.array([v for d in kept for v in d["vectors"]], dtype=np.float32)
    queries = []
    for i in range(150):
        words = " ".join(rng.choice(vocabulary) for _ in range(rng.choice([0, 1, 1, 2, 5])))
        near = None if i % 4 == 0 else rng.choice(shared) if i % 4 == 1 else vector()
        start = rng.choice([None, None, 300])
        end = rng.choice([None, None, 700])
        only = rng.choice([[], [], ["note", "pdf"]])
        allowed = {
            j for j, d in enumerate(owner)
            if d["captured_at"] >= (start or 0) and d["captured_at"] < (end or 9999)
            and (not only or d["kind"] in only)
        }  # fmt: skip
        if i >= 120:
            words = " ".join(
                rng.choice(["पानी", "किताबें", "दलील", "दिल", "मिट्टी", "घर", "pots"]) for _ in range(3)
            )
        rankings = [index.search(words, len(owner)), []]
        if near:
            asked = np.array([near], dtype=np.float32)
            rankings[1:] = vector_search(asked, vectors, range(len(owner)), len(owner))
        rankings = [[j for j in ranking if j in allowed] for ranking in rankings]
        queries.append({
            "text": words, "vector": near, "from": start, "before": end, "kinds": only,
            "found": [j + 1 for j in join(words, *rankings, 10)],  # chunk numbers in the database start at 1
        })  # fmt: skip
    return {"kept": len(kept), "documents": documents, "queries": queries}


def small_files() -> dict[str, dict]:
    rng = random.Random(29)
    raw = ["", " ", "\n\n", "a\t b\r\n\r\n\r\n  c\u200b d ", "\ufeffx", "def f():\n\treturn  1"]
    raw += [odd_text(rng, rng.randint(1, 40)) for _ in range(400)]
    limits = [(8, 2), (20, 5), (64, 16), (256, 32)]
    documents = [clean(odd_text(rng, rng.choice([1, 5, 30, 200, 600]))) for _ in range(80)]
    documents += ["", "x" * 900, "👩‍💻" * 300, "No space.Here. Then so.\n\n# Two\n\nShort."]
    titles = ["", "Glaze log", "The a", "👩‍💻 दिल्ली"]
    queries = ["", " ?! ", 'C++ "notes* NEAR(x)', "word " * 50, *(odd_text(rng, 8) for _ in range(150))]
    days = ("", "2026-01-05")
    phrases = ["", "the", "1,200", "1,2000", "a12.5", "3.5.", "1-", "1:2:3x", *WORDS]
    phrases += [odd_text(rng, 6) for _ in range(150)]
    return {
        "characters": {"unicode": unicodedata.unidata_version, "ranges": character_ranges()},
        "clean": {"cases": [[t, clean(t)] for t in raw]},
        "chunks": {
            "version": CHUNKER_VERSION,
            "cases": [chunk_case(rng.choice(titles), d, quarter, rng.choice(limits)) for d in documents],
        },
        "answers": {
            "words": [[t, words(t)] for t in phrases],
            "passages": [[t, "text", d, passage_text(t, "text", d)] for t in ("", "T") for d in days],
            "spans": [span_case(rng) for _ in range(14)],
            "choices": [choice_case(rng) for _ in range(200)],
        },
        "queries": {"cases": [[q, fts_query(q)] for q in queries]},
        "search": search_file(),
    }  # fmt: skip


def as_json(content: dict) -> str:
    return json.dumps(content, ensure_ascii=False, separators=(",", ":")) + "\n"


def token_rows(tokenizer_file: str, texts: list[str], documents: list[tuple[str, str]]) -> list[dict]:
    """Texts with their token numbers and places, then whole documents with their real chunks."""
    tokenizer = load_tokenizer(tokenizer_file)

    def tokens(text: str):
        return tokenizer.encode(text, add_special_tokens=False)

    rows = []
    for text in texts:
        found, at = tokens(text), utf16(text)
        rows.append({"text": text, "ids": found.ids, "offsets": [[at[a], at[b]] for a, b in found.offsets]})
    for title, document in documents:
        rows.append(chunk_case(title, document, lambda t: len(tokens(t).ids), (256, 32)))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--tokens", type=Path)
    parser.add_argument("--tokenizer", default="runs/answer2/answer2/17m-taught/model/tokenizer.json")
    parser.add_argument("--bench", type=Path, default=Path("runs/bench/dev/documents.jsonl"))
    parser.add_argument("--passages", type=Path, default=Path("data/answer/validation.jsonl"))
    args = parser.parse_args()
    if not args.tokens:
        FOLDER.mkdir(parents=True, exist_ok=True)
        for name, content in small_files().items():
            (FOLDER / f"{name}.json").write_text(as_json(content), encoding="utf-8", newline="\n")
        return
    rng = random.Random(31)
    documents = [(d["title"], clean(d["text"])) for d in read_jsonl(args.bench)]
    documents += [("", clean(odd_text(rng, 1500))) for _ in range(100)]
    real = dict.fromkeys(clean(t) for r in read_jsonl(args.passages) for t in (r["question"], r["text"]))
    texts = [t for t in islice(real, 8000) if t]
    while len(texts) < 10_000:
        if text := clean(odd_text(rng, rng.randint(1, 60))):
            texts.append(text)
    args.tokens.parent.mkdir(parents=True, exist_ok=True)
    rows = token_rows(args.tokenizer, texts, documents)
    args.tokens.write_text("".join(map(as_json, rows)), encoding="utf-8", newline="\n")
    print(f"{len(texts):,} texts and {len(documents)} documents in {args.tokens}")


if __name__ == "__main__":
    main()
