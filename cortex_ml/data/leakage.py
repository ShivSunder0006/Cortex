"""Finds training examples that also appear in a test set, word for word or almost.

A model that has seen the test looks better than it is. Every training set therefore goes through
`TestContent.filter` before it is written, and its manifest names the test sets it was checked against.

Texts are compared by the runs of words they share. A run is a few words in a row, stored as a number.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml

from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.evaluate.answers import words

BASELINES = Path("configs/retrieval_baselines.yaml")
# How many words make a run, and which share of the shorter text has to be found in the other one.
QUESTION_RUN, QUESTION_SHARE = 3, 0.8
PASSAGE_RUN, PASSAGE_SHARE = 8, 0.5


class _Matcher:
    """Looks up which known texts share most of their word runs with a new text."""

    def __init__(self, run: int, share: float):
        self.run, self.share = run, share
        self.word_ids: dict[str, int] = {}
        self.random = np.random.default_rng(0)
        self.word_hashes = self.random.integers(1, 2**63, size=1024, dtype=np.uint64)
        self.weights = self.random.integers(1, 2**63, size=run, dtype=np.uint64) | np.uint64(1)
        self.parts: list[np.ndarray] = []
        self.sizes: list[int] = []
        self.names: list[str] = []
        self.runs = np.empty(0, dtype=np.uint64)
        self.owners = np.empty(0, dtype=np.int64)
        self.stale = False

    def _hashes(self, text: str) -> np.ndarray:
        ids = [self.word_ids.setdefault(w, len(self.word_ids)) for w in words(text)]
        while len(self.word_ids) > len(self.word_hashes):
            more = self.random.integers(1, 2**63, size=len(self.word_hashes), dtype=np.uint64)
            self.word_hashes = np.concatenate([self.word_hashes, more])
        if not ids:
            return np.empty(0, dtype=np.uint64)
        # A text shorter than one run counts as a single run, so it only matches itself.
        ids_array = np.array(ids + [ids[-1]] * (self.run - len(ids)))
        windows = np.lib.stride_tricks.sliding_window_view(self.word_hashes[ids_array], self.run)
        # Overflow is intended: this is arithmetic modulo 2^64.
        return np.unique((windows * self.weights).sum(axis=1, dtype=np.uint64))

    def add(self, name: str, text: str) -> None:
        hashes = self._hashes(text)
        self.parts.append(hashes)
        self.sizes.append(len(hashes))
        self.names.append(name)
        self.stale = True

    def find(self, text: str) -> str | None:
        """The name of a known text that is the same or nearly the same."""
        if self.stale:
            runs = np.concatenate(self.parts)
            owners = np.repeat(np.arange(len(self.sizes)), self.sizes)
            order = np.argsort(runs, kind="stable")
            self.runs, self.owners, self.stale = runs[order], owners[order], False
        hashes = self._hashes(text)
        low = np.searchsorted(self.runs, hashes, side="left")
        high = np.searchsorted(self.runs, hashes, side="right")
        hits: Counter[int] = Counter()
        for a, b in zip(low[high > low], high[high > low], strict=True):
            hits.update(self.owners[a:b].tolist())
        for owner, shared in hits.most_common():
            if shared >= self.share * min(len(hashes), self.sizes[owner]):
                return self.names[owner]
        return None


@dataclass(frozen=True)
class Leak:
    test_set: str
    kind: str
    text: str


@dataclass
class TestContent:
    """Everything a model must not have seen."""

    __test__ = False  # Not a pytest class.

    sets: list[str] = field(default_factory=list)
    questions: _Matcher = field(default_factory=lambda: _Matcher(QUESTION_RUN, QUESTION_SHARE))
    passages: _Matcher = field(default_factory=lambda: _Matcher(PASSAGE_RUN, PASSAGE_SHARE))

    def add(self, name: str, questions: Iterable[str], passages: Iterable[str]) -> None:
        self.sets.append(name)
        for q in questions:
            self.questions.add(name, q)
        for p in passages:
            self.passages.add(name, p)

    def leak(self, question: str, passage: str) -> Leak | None:
        if question and (found := self.questions.find(question)):
            return Leak(found, "question", question)
        if passage and (found := self.passages.find(passage)):
            return Leak(found, "passage", passage[:200])
        return None

    def filter(self, pairs: Sequence, text_of=lambda p: (p.question, p.text)) -> tuple[list, list[Leak]]:
        """Splits examples into clean ones and the reasons why the others were dropped."""
        clean, leaks = [], []
        # Many questions share a passage, so each passage is only looked up once.
        seen: dict[str, str | None] = {}
        for pair in pairs:
            question, passage = text_of(pair)
            if found := self.questions.find(question):
                leaks.append(Leak(found, "question", question))
                continue
            if passage not in seen:
                seen[passage] = self.passages.find(passage)
            if found := seen[passage]:
                leaks.append(Leak(found, "passage", passage[:200]))
                continue
            clean.append(pair)
        return clean, leaks


def required_sets(config: Path = BASELINES) -> list[str]:
    """Every test set in the baseline config, so a set that is added there is checked here too."""
    return [*yaml.safe_load(config.read_text(encoding="utf-8"))["datasets"], "squad-validation"]


def load_test_content(config: Path = BASELINES) -> TestContent:
    """All test sets. CortexBench is planned by a program, so its questions exist before its texts do."""
    import pyarrow.parquet as pq

    from cortex_ml.data.bench.build import SQUAD_COMMIT, load_plan
    from cortex_ml.data.hub import dataset_file
    from cortex_ml.data.retrieval_sets import load_beir

    content = TestContent()
    for name, source in yaml.safe_load(config.read_text(encoding="utf-8"))["datasets"].items():
        if "folder" not in source:
            data = load_beir(name, source["repo"], source["commit"], source["qrels_commit"])
            content.add(name, data.questions.values(), (d.text for d in data.documents.values()))
            continue
        documents, questions, _ = load_plan(Path(source["folder"]).name)
        texts = [q.text for q in questions]
        passages = [" ".join(s.text for s in d.statements) for d in documents]
        folder = Path(source["folder"])
        if (folder / "manifest.json").exists():
            texts += [q["text"] for q in read_jsonl(folder / "questions.jsonl")]
            passages += [d["text"] for d in read_jsonl(folder / "documents.jsonl")]
        content.add(name, texts, passages)

    file = dataset_file("rajpurkar/squad_v2", SQUAD_COMMIT, "squad_v2/validation-00000-of-00001.parquet")
    rows = pq.read_table(file, columns=["question", "context"]).to_pydict()
    content.add("squad-validation", rows["question"], dict.fromkeys(rows["context"]))
    return content
