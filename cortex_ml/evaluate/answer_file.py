"""Compares the small files of CortexAnswer, run by llama.cpp, with the full model in PyTorch.

    python -m cortex_ml.evaluate.answer_file --config configs/answer_file.yaml

llama.cpp gives one vector per piece. The last layer, two numbers per piece, is applied here, as in the app.
Uses choosing questions only, never test questions. The rules are in the config.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import yaml

from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.evaluate.short_answers import (
    average,
    choose_careful_limits,
    compose,
    f1,
    load_questions,
    score,
)
from cortex_ml.evaluate.stats import paired_difference
from cortex_ml.generation.server import Server, llama_server
from cortex_ml.generation.spans import Span, Window, best_span, load_tokenizer, passage_text, windows
from cortex_ml.train.common import write_report

OPTIONS = ["--embeddings", "--pooling", "none", "-c", "4096", "-b", "2048", "-ub", "2048", "-np", "8"]
OPTIONS += ["-kvu", "-t", "8"]


def token_vectors(server: Server, parts: list[Window]) -> Iterator[np.ndarray]:
    """One row per piece, not scaled to unit length: the last layer needs the real size."""

    def one(part: Window) -> np.ndarray:
        rows = np.array(server.post("/embedding", content=part.ids)[0]["embedding"], dtype=np.float32)
        if len(rows) != len(part.ids):
            raise ValueError(f"{len(rows)} vectors for {len(part.ids)} pieces")
        return rows

    with ThreadPoolExecutor(8) as pool:
        yield from pool.map(one, parts)


def torch_vectors(folder: Path, parts: list[Window], pad_id: int) -> tuple[list[np.ndarray], np.ndarray]:
    """The vectors, and the last layer: one row of weights per number, with its constant at the end."""
    import torch

    from cortex_ml.train.answerer import SpanModel, pad

    model = SpanModel.load(folder)
    out: list[np.ndarray] = [np.empty(0)] * len(parts)
    order = sorted(range(len(parts)), key=lambda i: len(parts[i].ids))
    with torch.inference_mode():
        for i in range(0, len(order), 32):
            near = order[i : i + 32]
            ids, mask = pad([parts[j] for j in near], pad_id)
            hidden = model.encoder(input_ids=ids, attention_mask=mask).last_hidden_state.numpy()
            for j, rows in zip(near, hidden, strict=True):
                out[j] = rows[: len(parts[j].ids)].copy()
        head = torch.cat([model.head.weight, model.head.bias[:, None]], 1).numpy()
    return out, head


def cosines(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=Path("reports/answers/answer_file.json"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    folder = Path(config["model"])
    tokenizer = load_tokenizer(str(folder / "tokenizer.json"))

    questions, sources = load_questions(Path(config["bench"]))
    groups = {n: q["thread"] for n, q in questions.items()}
    rows = read_jsonl(Path(config["squad"]))
    rows = random.Random(config["seed"]).sample(rows, config["squad_questions"])
    squad_least = json.loads(Path(config["held"]).read_text(encoding="utf-8"))["held.jsonl"]["least"]
    pairs = [(q, s) for q in questions for s in sources[q]]
    asked = [questions[q]["text"] for q, _ in pairs] + [r["question"] for r in rows]
    texts = [passage_text(s["title"], s["text"], s["day"]) for _, s in pairs]
    texts += [passage_text(r["title"], r["text"], r.get("day", "")) for r in rows]
    parts = windows(tokenizer, asked, texts)
    flat = [w for p in parts for w in p]
    on_dev = sum(len(p) for p in parts[: len(pairs)])
    print(f"{len(texts)} passages, {len(flat)} parts", flush=True)

    def read(vectors: list[np.ndarray]) -> tuple[dict[str, list[Span]], list[Span]]:
        found = iter(v @ head[:, :-1].T + head[:, -1] for v in vectors)
        spans = [best_span(t, p, [next(found) for _ in p]) for t, p in zip(texts, parts, strict=True)]
        first = iter(spans[: len(pairs)])
        return {q: [next(first) for _ in sources[q]] for q in questions}, spans[len(pairs) :]

    def judge(vectors: list[np.ndarray], limits: tuple | None) -> tuple[dict[str, dict], tuple]:
        dev, squad = read(vectors)
        limits = limits or choose_careful_limits(dev, questions, sources, config)
        values = score(compose(dev, sources, *limits), questions, sources)
        values["squad_f1"] = {
            str(i): f1(s.text if s.score >= squad_least else "", r["answers"])
            for i, (s, r) in enumerate(zip(squad, rows, strict=True))
        }
        return values, limits

    started = time.monotonic()
    expected, head = torch_vectors(folder, flat, tokenizer.token_to_id("[PAD]"))
    full, limits = judge(expected, None)
    before = {m: average(full[m]) for m in ("correct", "strict", "false_answer", "false_refusal", "squad_f1")}
    print(f"pytorch, limits {limits}: {before}, {time.monotonic() - started:.0f} s", flush=True)

    results: dict[str, dict] = {}
    search = Path(config["search_file"]).stat().st_size
    for name, file in config["files"].items():
        started, path = time.monotonic(), Path(config["out"]) / file
        with llama_server(path, OPTIONS) as server:
            vectors = list(token_vectors(server, flat))
        near = np.concatenate([cosines(a, b) for a, b in zip(expected[:on_dev], vectors, strict=False)])
        values, _ = judge(vectors, limits)
        loss = {
            m: vars(paired_difference(values[m], full[m], None if m == "squad_f1" else groups))
            for m in ("correct", "strict", "squad_f1")
        }
        size = (path.parent / config.get("shipped", {}).get(name, file)).stat().st_size
        total = (size + search) / 1e6
        results[name] = {
            "bytes": size, "with_search_mb": total,
            "scores": {m: average(values[m]) for m in before}, "change": loss,
            "cosine_min": float(near.min()), "cosine_mean": float(near.mean()),
            "passed": all(g["mean"] >= -config["max_loss"] for g in loss.values())
            and average(values["false_answer"]) <= config["max_false_dev"],
        }  # fmt: skip
        results[name]["fits"] = total <= config["max_megabytes"]
        print(name, json.dumps(results[name]), f"{time.monotonic() - started:.0f} s", flush=True)

    good = [n for n, r in results.items() if r["passed"] and r["fits"]]
    ships = min(good, key=lambda n: results[n]["bytes"], default=None)
    same = results["f16"]["cosine_min"] >= config["min_cosine"]
    write_report(args.report, config, limits=list(limits), pytorch=before, results=results,
                 f16_matches=same, ships=ships)  # fmt: skip
    print(f"F16 matches PyTorch: {same}. Ships: {ships}")


if __name__ == "__main__":
    main()
