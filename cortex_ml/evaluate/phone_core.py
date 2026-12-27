"""Runs the final files of the Core pack in the app on a connected phone and compares them with PyTorch.

    python -m cortex_ml.evaluate.phone_core --config configs/phone_core.yaml --serial SERIAL

Needs the debug app on the phone. Uses choosing questions only. The rules are in the config.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np
import yaml

from cortex_ml.data.hub import model_folder
from cortex_ml.device import Device
from cortex_ml.evaluate.answer_file import torch_vectors
from cortex_ml.evaluate.ranking import score_run
from cortex_ml.evaluate.retrieval_baselines import (
    CACHE,
    CHUNK_DEPTH,
    document_run,
    load_set,
    passages,
    token_counter,
)
from cortex_ml.evaluate.short_answers import average, compose, load_questions, score
from cortex_ml.evaluate.stats import paired_difference
from cortex_ml.generation.spans import best_span, load_tokenizer, passage_text, windows
from cortex_ml.retrieval.dense import Embedder, EmbedderSpec, vector_search
from cortex_ml.train.common import write_report

BENCH = "cortexbench-dev"


def on_phone(device: Device, gguf: Path, texts: list, pooling: str, head: np.ndarray | None = None) -> dict:
    extras = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, data in {"texts": texts, "head": None if head is None else head.tolist()}.items():
            if data is None:
                continue
            file = Path(tmp) / f"core_{name}.json"
            file.write_text(json.dumps(data), encoding="utf-8")
            device.shell(f"rm -f /data/local/tmp/cortex/{file.name}")
            extras[name] = device.push(file)
    return device.run_harness(mode="embed", model=device.push(gguf), pooling=pooling, ctx=512, **extras)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--serial")
    parser.add_argument("--out", type=Path, default=Path("reports/phone_core"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    base = yaml.safe_load(Path(config["base"]).read_text(encoding="utf-8"))
    device = Device.pick(args.serial)

    # Search: the phone gets plain text and makes its own tokens.
    data = load_set(BENCH, base["datasets"][BENCH])
    ready = passages(data, token_counter(base["chunk_tokenizer"]))
    m = base["models"]["granite-embedding-small"]
    folder = str(model_folder("granite-embedding-small", m["repo"], m["commit"]))
    embedder = Embedder(EmbedderSpec("granite-embedding-small", folder, m["pooling"], m["max_tokens"]))
    asked = list(data.questions.values())
    texts = [*ready.texts, *asked]
    ids = [embedder.tokenizer(t, split_special_tokens=True)["input_ids"] for t in texts]
    if max(map(len, ids)) > m["max_tokens"]:
        raise ValueError("a passage is too long for the search model")
    found = on_phone(device, Path(config["search"]), texts, "CLS")
    wrong = sum(a != b["tokens"] for a, b in zip(ids, found["items"], strict=True))
    vectors = np.array([i["vector"] for i in found["items"]], dtype=np.float32)
    split = len(ready.texts)
    full = np.concatenate([embedder.encode_cached(t, CACHE) for t in (ready.texts, asked)])

    def ndcg(v: np.ndarray) -> dict[str, float]:
        hits = vector_search(v[split:], v[:split], range(split), CHUNK_DEPTH)
        run = dict(zip(data.questions, hits, strict=True))
        return score_run(document_run(run, ready), data.qrels)["ndcg@10"]

    small, large = ndcg(vectors), ndcg(full)
    change = paired_difference(small, large, data.groups or None)
    search = {
        "texts": len(texts), "token_mismatches": wrong, "ms_per_text": found["total_ms"] / len(texts),
        "cosine_mean": float((vectors * full).sum(1).mean()), "memory_end": found["memory_end"],
        "pytorch": average(large), "ndcg@10": average(small), "change": vars(change),
        "passed": wrong == 0 and change.mean >= -config["max_loss"],
    }  # fmt: skip
    print("search", json.dumps(search), flush=True)

    # Answers: the tokens come from the reference code, because the app does not build these inputs yet.
    folder = Path(config["model"])
    tokenizer = load_tokenizer(str(folder / "tokenizer.json"))
    questions, sources = load_questions(Path(config["bench"]))
    groups = {n: q["thread"] for n, q in questions.items()}
    pairs = [(q, s) for q in questions for s in sources[q]]
    texts = [passage_text(s["title"], s["text"], s["day"]) for _, s in pairs]
    parts = windows(tokenizer, [questions[q]["text"] for q, _ in pairs], texts)
    flat = [w for p in parts for w in p]
    hidden, head = torch_vectors(folder, flat, tokenizer.token_to_id("[PAD]"))

    def judge(marks: list[np.ndarray]) -> dict[str, dict[str, float]]:
        rows = iter(marks)
        spans = iter([best_span(t, p, [next(rows) for _ in p]) for t, p in zip(texts, parts, strict=True)])
        by_question = {q: [next(spans) for _ in sources[q]] for q in questions}
        return score(compose(by_question, sources, *config["limits"]), questions, sources)

    large = judge([v @ head[:, :-1].T + head[:, -1] for v in hidden])
    found = on_phone(device, Path(config["answer"]), [w.ids for w in flat], "NONE", head)
    small = judge([np.array(i["vector"], dtype=np.float32).reshape(-1, 2) for i in found["items"]])
    changes = {k: paired_difference(small[k], large[k], groups) for k in ("correct", "strict")}
    shown = ("correct", "strict", "false_answer", "false_refusal")
    answer = {
        "texts": len(flat), "ms_per_text": found["total_ms"] / len(flat), "memory_end": found["memory_end"],
        "pytorch": {k: average(large[k]) for k in shown}, "phone": {k: average(small[k]) for k in shown},
        "change": {k: vars(v) for k, v in changes.items()},
        "passed": all(v.mean >= -config["max_loss"] for v in changes.values())
        and average(small["false_answer"]) <= config["max_false_dev"],
    }  # fmt: skip
    print("answer", json.dumps(answer), flush=True)
    passed = search["passed"] and answer["passed"]
    args.out.mkdir(parents=True, exist_ok=True)
    name = found["device"].lower().replace(" ", "-")
    write_report(args.out / f"{name}.json", config, device=found["device"], chip=found["chip"],
                 cpu_features=found["cpu_features"], search=search, answer=answer, passed=passed)  # fmt: skip
    print(f"passed: {passed}")


if __name__ == "__main__":
    main()
