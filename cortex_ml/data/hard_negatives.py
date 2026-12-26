"""Finds wrong passages that look right, so that a search model learns the difference.

    python -m cortex_ml.data.hard_negatives --config configs/hard_negatives.yaml

Keywords and stock Granite each propose passages for every question. Dropped are all known right passages,
passages that hold the answer text, and passages that are nearly the same as a right one. In the public sets
a passage that Granite scores about as high as the right one is dropped too, since nobody checked it.
Synthetic notes do not need that rule: the program knows which note holds which fact. Their candidates come
only from the notes of the same person, and a note with an older or newer value is never used as wrong.

With `must_find`, a public question is dropped if neither search finds a right passage among its candidates.
That is for sources where some answers do not fit their question.

Writes passages.jsonl (one text per line) and hard.jsonl, whose rows name passages by line number.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from itertools import zip_longest
from pathlib import Path

import numpy as np
import yaml

from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.evaluate.answers import words
from cortex_ml.retrieval.keyword import KeywordIndex
from cortex_ml.train.common import write_report

# A search for facts, not advice. The review showed that such a question fits several notes equally well.
ADVICE = re.compile(r"\b(best|ideal|suitable|recommend\w*|should|would)\b", re.IGNORECASE)
BLOCK = 20_000  # texts per saved file of vectors


@dataclass
class Question:
    text: str
    source: str
    right: list[int] = field(default_factory=list)
    never: set[int] = field(default_factory=set)  # not right, but not wrong either
    answers: set[str] = field(default_factory=set)
    library: str = ""


def plain(text: str) -> str:
    """Only words, with a space on both sides, so whole answers can be found with `in`."""
    return f" {' '.join(words(text))} "


def pick(
    question: Question,
    proposals: Sequence[Sequence[int]],
    score: dict[int, float],
    texts: Sequence[str],
    limit: float,
    same: set[int],
    keep: int,
) -> list[int]:
    """Takes turns between the proposal lists, best first, and skips whatever might be right."""
    chosen: list[int] = []
    for turn in zip_longest(*proposals):
        for i in turn:
            if i is None or i in chosen or i in question.right or i in question.never or i in same:
                continue
            if score[i] >= limit or any(a in texts[i] for a in question.answers):
                continue
            chosen.append(i)
            if len(chosen) == keep:
                return chosen
    return chosen


def public_answers(config: Path) -> dict[str, set[str]]:
    import pyarrow.parquet as pq

    from cortex_ml.data.hub import dataset_file

    answers: dict[str, set[str]] = {}
    for name, source in yaml.safe_load(config.read_text(encoding="utf-8"))["sources"].items():
        column = "answers" if name == "squad" else "answer"
        for file in source["files"]:
            path = dataset_file(source["repo"], source["commit"], file)
            table = pq.read_table(path, columns=["question", column]).to_pydict()
            for question, value in zip(table["question"], table[column], strict=True):
                found = value["text"] if name == "squad" else [value]
                answers.setdefault(plain(question), set()).update(plain(a) for a in found)
    return {q: {a for a in some if a.strip() not in ("", "yes", "no")} for q, some in answers.items()}


def sources(config: dict) -> dict[str, str]:
    """Hashes of the files this is made from. Their reports name the test sets they were checked against."""
    files = {"pairs": Path(config["pairs"])}
    if config.get("notes"):
        notes = Path(config["notes"])
        files |= {"notes": notes / "notes.jsonl", "questions": notes / "questions.jsonl"}
    return {name: hashlib.sha256(file.read_bytes()).hexdigest() for name, file in files.items()}


def load(config: dict) -> tuple[list[dict], list[Question]]:
    """All passages without repeats, public ones first, and every question once with all its right ones."""
    ids: dict[tuple[str, str], int] = {}
    passages: list[dict] = []

    def add(title: str, text: str, library: str = "") -> int:
        key = (library + title, text)
        if key not in ids:
            ids[key] = len(passages)
            passages.append({"title": title, "text": text, "library": library})
        return ids[key]

    questions: dict[str, Question] = {}
    answers = public_answers(Path(config["pairs_config"])) if "pairs_config" in config else {}
    for p in read_jsonl(Path(config["pairs"])):
        key = plain(p["question"])
        q = questions.setdefault(key, Question(p["question"], p["source"], answers=answers.get(key, set())))
        if (i := add(p["title"], p["text"])) not in q.right:
            q.right.append(i)

    if not config.get("notes"):
        return passages, list(questions.values())
    folder = Path(config["notes"])
    notes = {n["id"]: add(n["title"], n["text"], n["library"]) for n in read_jsonl(folder / "notes.jsonl")}
    asked = list(questions.values())
    for q in read_jsonl(folder / "questions.jsonl"):
        if q["documents"] and not ADVICE.search(q["text"]):
            held = {plain(v) for value in q["required"] for v in value}
            right, never = ([notes[d] for d in q[k]] for k in ("documents", "other_time_documents"))
            asked.append(Question(q["text"], "notes", right, set(never), held, q["library"]))
    return passages, asked


def rare_words(text: str, common: set[str]) -> str:
    asked = words(text)
    return " ".join([w for w in asked if w not in common] or asked)


_index: KeywordIndex | None = None


def _open(texts: list[str]) -> None:
    global _index
    _index = KeywordIndex(range(len(texts)), texts)


def _search(job: tuple[list[str], int]) -> list[list[int]]:
    assert _index is not None
    return [_index.search(query, job[1]) for query in job[0]]


def keyword_search(queries: list[str], texts: list[str], limit: int, processes: int = 3) -> list[list[int]]:
    jobs = [(queries[i : i + 2000], limit) for i in range(0, len(queries), 2000)]
    found: list[list[int]] = []
    with ProcessPoolExecutor(processes, initializer=_open, initargs=(texts,)) as pool:
        for n, part in enumerate(pool.map(_search, jobs), 1):
            found += part
            if n % 10 == 0:
                print(f"keywords: {n} of {len(jobs)}", flush=True)
    return found


def encode(config: dict, texts: list[str], what: str) -> np.ndarray:
    """Vectors in blocks. Finished blocks are found again after an interruption."""
    from cortex_ml.data.hub import model_folder
    from cortex_ml.retrieval.dense import Embedder, EmbedderSpec

    m = config["model"]
    folder = str(model_folder(m["name"], m["repo"], m["commit"]))
    embedder = Embedder(EmbedderSpec(m["name"], folder, m["pooling"], m["max_tokens"]))
    parts = []
    for start in range(0, len(texts), BLOCK):
        block = texts[start : start + BLOCK]
        parts.append(embedder.encode_cached(block, Path("runs/embeddings")).astype(np.float16))
        print(f"{what}: {start + len(block):,} of {len(texts):,}", flush=True)
    return np.concatenate(parts)


def mine(
    config: dict, passages: list[dict], questions: list[Question], asked: np.ndarray, vectors: np.ndarray
) -> Iterable[tuple[Question, list[int] | None]]:
    """Every question with its wrong passages, or with None if the question is not to be used."""
    import torch

    device = "cuda" if torch.cuda.is_available() else "cpu"
    kind = torch.float16 if device == "cuda" else torch.float32
    both = [f"{p['title']}\n{p['text']}" for p in passages]
    texts = [plain(t) for t in both]
    public = sum(not p["library"] for p in passages)  # these come first
    count = Counter(w for t in texts[:public] for w in set(t.split()))
    common = {w for w, n in count.items() if n > config["common_word"] * public}
    split = sum(q.source != "notes" for q in questions)
    keywords = keyword_search([rare_words(q.text, common) for q in questions[:split]], both[:public],
                              config["candidates"])  # fmt: skip
    print("keywords done", flush=True)

    # Public questions: search all public passages, a few hundred questions at a time.
    known = torch.tensor(vectors[:public], device=device, dtype=kind)
    for start in range(0, split, 256):
        stop = min(start + 256, split)
        scores = torch.tensor(asked[start:stop], device=device, dtype=kind) @ known.T
        near = scores.topk(min(config["candidates"], public), dim=1).indices.tolist()
        wanted = [sorted({*near[k], *keywords[start + k], *questions[start + k].right})
                  for k in range(stop - start)]  # fmt: skip
        width = max(map(len, wanted))
        index = torch.tensor([w + [w[0]] * (width - len(w)) for w in wanted], device=device)
        values = scores.gather(1, index).float().cpu().numpy()
        for k, w in enumerate(wanted):
            q = questions[start + k]
            if config.get("must_find") and not {*near[k], *keywords[start + k]} & set(q.right):
                yield q, None
                continue
            score = dict(zip(w, values[k].tolist(), strict=False))
            likeness = vectors[w].astype(np.float32) @ vectors[q.right].astype(np.float32).T
            same = {i for i, v in zip(w, likeness.max(axis=1), strict=True) if v >= config["same_passage"]}
            # HotpotQA questions have two right articles, and one of them often looks unrelated.
            limit = max(score[i] for i in q.right) - config["margin"]
            yield q, pick(q, [near[k], keywords[start + k]], score, texts, limit, same, config["keep"])
    del known

    # Synthetic notes: only the notes of the same person.
    own: dict[str, list[int]] = {}
    for i in range(public, len(passages)):
        own.setdefault(passages[i]["library"], []).append(i)
    indexes = {name: KeywordIndex(ids, [both[i] for i in ids]) for name, ids in own.items()}
    for n in range(split, len(questions)):
        q, ids = questions[n], own[questions[n].library]
        values = vectors[ids].astype(np.float32) @ asked[n].astype(np.float32)
        near = [ids[i] for i in np.argsort(-values, kind="stable")]
        score = dict(zip(ids, values.tolist(), strict=True))
        yield q, pick(q, [near, indexes[q.library].search(q.text, len(ids))], score, texts, 2.0, set(),
                      config["keep"])  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("data/train"))
    parser.add_argument("--report", type=Path, default=Path("reports/data/hard_negatives.json"))
    parser.add_argument("--limit", type=int, help="only this many public questions, for a trial")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    passages, questions = load(config)
    if args.limit:
        public = [q for q in questions if q.source != "notes"]
        step = max(1, len(public) // args.limit)
        questions = public[::step][: args.limit] + [q for q in questions if q.source == "notes"]
    print(f"{len(questions):,} questions, {len(passages):,} passages", flush=True)
    vectors = encode(config, [f"{p['title']}\n{p['text']}" if p["title"] else p["text"] for p in passages],
                     "passages")  # fmt: skip
    asked = encode(config, [q.text for q in questions], "questions")

    args.out.mkdir(parents=True, exist_ok=True)
    found: dict[str, Counter[int]] = {}
    pairs: Counter[str] = Counter()
    not_found = 0
    with (args.out / "hard.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for q, wrong in mine(config, passages, questions, asked, vectors):
            if wrong is None:
                not_found += 1
                continue
            found.setdefault(q.source, Counter())[len(wrong)] += 1
            for right in q.right:
                row = {"question": q.text, "source": q.source, "right": right, "wrong": wrong}
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                pairs[q.source] += 1
    with (args.out / "passages.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps({"title": p["title"], "text": p["text"]}, ensure_ascii=False) + "\n"
                     for p in passages)  # fmt: skip
    digest = {n: hashlib.sha256((args.out / n).read_bytes()).hexdigest()
              for n in ("hard.jsonl", "passages.jsonl")}  # fmt: skip
    facts = {
        "made_from": sources(config), "passages": len(passages),
        "questions": len(questions), "rows": dict(pairs), "right_not_found": not_found,
        "questions_by_number_found": {s: dict(sorted(c.items())) for s, c in found.items()}, "sha256": digest,
    }  # fmt: skip
    write_report(args.report, config, **facts)
    print(json.dumps(facts, indent=1))


if __name__ == "__main__":
    main()
