"""Compares the small file of the search model, run by llama.cpp, with the full model in PyTorch.

    python -m cortex_ml.evaluate.search_files --config configs/trim_search.yaml

Uses choosing questions only, never test questions. The rule is in the config.
"""

from __future__ import annotations

import argparse
import random
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import yaml

from cortex_ml.data.hub import model_folder, tokenizer_file
from cortex_ml.data.retrieval_sets import RetrievalSet
from cortex_ml.evaluate.choose_blend import choosing_set
from cortex_ml.evaluate.ranking import score_run
from cortex_ml.evaluate.retrieval_baselines import (
    CACHE,
    CHUNK_DEPTH,
    document_run,
    hybrid_run,
    keyword_run,
    load_set,
    passages,
    token_counter,
)
from cortex_ml.evaluate.stats import paired_difference
from cortex_ml.export.check_trimmed_gguf import compare_pieces
from cortex_ml.export.trim_vocab import ROUND_TRIPS
from cortex_ml.generation.server import Server, llama_server
from cortex_ml.retrieval.dense import Embedder, EmbedderSpec, vector_search
from cortex_ml.train.common import write_report

BENCH = "cortexbench-dev"
OPTIONS = ["--embeddings", "--pooling", "cls", "-c", "4096", "-b", "2048", "-ub", "2048", "-np", "8", "-kvu"]
OPTIONS += ["-t", "8"]


def sample_documents(data: RetrievalSet, others: int, seed: int) -> RetrievalSet:
    """All right documents and `others` more at random, in their old order."""
    right = {d for judged in data.qrels.values() for d in judged}
    rest = [d for d in data.documents if d not in right]
    kept = right | set(random.Random(seed).sample(rest, min(others, len(rest))))
    return replace(data, documents={d: t for d, t in data.documents.items() if d in kept})


def encode(server: Server, tokenizer, texts: list[str]) -> np.ndarray:
    """Unit-length vectors. The cut at 512 pieces is the same as in PyTorch."""
    ids = [e.ids for e in tokenizer.encode_batch(texts)]
    order = sorted(range(len(ids)), key=lambda i: len(ids[i]))
    batches = [order[i : i + 16] for i in range(0, len(order), 16)]

    def one(batch: list[int]) -> list[list[float]]:
        rows = server.post("/v1/embeddings", input=[ids[i] for i in batch])["data"]
        return [r["embedding"] for r in sorted(rows, key=lambda r: r["index"])]

    with ThreadPoolExecutor(3) as pool:
        found = np.array([v for part in pool.map(one, batches) for v in part], dtype=np.float32)
    out = np.empty_like(found)
    out[order] = found
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=Path("reports/trim_search.json"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    base = yaml.safe_load(Path(config["base"]).read_text(encoding="utf-8"))

    from tokenizers import Tokenizer

    count = token_counter(base["chunk_tokenizer"])
    full = {BENCH: load_set(BENCH, base["datasets"][BENCH])}
    full |= {n: choosing_set(n, base["datasets"][n], split) for n, split in config["splits"].items()}

    # PyTorch vectors are cached for all documents, so samples are taken from them.
    m = base["models"]["granite-embedding-small"]
    folder = str(model_folder("granite-embedding-small", m["repo"], m["commit"]))
    embedder = Embedder(EmbedderSpec("granite-embedding-small", folder, m["pooling"], m["max_tokens"]))
    sets, ready, torch_vectors = {}, {}, {}
    for name, data in full.items():
        everything = passages(data, count)
        vectors = embedder.encode_cached(everything.texts, CACHE)
        if name in config["sample"]:
            data = sample_documents(data, config["sample"][name], config["seed"])
            rows = [i for i, owner in enumerate(everything.owners) if owner in data.documents]
            vectors = vectors[rows]
        sets[name], ready[name] = data, passages(data, count)
        if len(vectors) != len(ready[name].texts):
            raise ValueError(f"{name}: {len(vectors)} vectors for {len(ready[name].texts)} passages")
        torch_vectors[name] = (vectors, embedder.encode_cached(list(data.questions.values()), CACHE))
    del embedder
    print("PyTorch vectors ready", flush=True)

    keywords = {n: keyword_run(data, ready[n]) for n, data in sets.items()}

    def scores(name: str, documents: np.ndarray, questions: np.ndarray) -> dict[str, dict[str, float]]:
        found = vector_search(questions, documents, range(len(documents)), CHUNK_DEPTH)
        alone = dict(zip(sets[name].questions, found, strict=True))
        runs = {"vectors": alone, "with keywords": hybrid_run(keywords[name], alone)}
        return {
            k: score_run(document_run(r, ready[name]), sets[name].qrels)["ndcg@10"] for k, r in runs.items()
        }

    expected = {n: scores(n, *v) for n, v in torch_vectors.items()}
    out = Path(config["out"])
    candidates = {
        "untrimmed": (Path(config["untrimmed"]), tokenizer_file(**config["tokenizer"])),
        "trimmed": (out / "granite-trimmed-q4.gguf", out / "tokenizer.json"),
    }
    results, pieces = {}, {}
    for label, (gguf, tokenizer_json) in candidates.items():
        tokenizer = Tokenizer.from_file(str(tokenizer_json))
        tokenizer.no_padding()
        tokenizer.no_truncation()
        tokenizer.encode_special_tokens = True
        with llama_server(gguf, OPTIONS) as server:
            texts = [*ROUND_TRIPS, *(t for n in sets for t in ready[n].texts[:75])]
            pieces[label] = compare_pieces(server, tokenizer, texts)
            print(label, pieces[label], flush=True)
            tokenizer.enable_truncation(m["max_tokens"])
            results[label] = {}
            for name, data in sets.items():
                started = time.monotonic()
                got = scores(
                    name,
                    encode(server, tokenizer, ready[name].texts),
                    encode(server, tokenizer, list(data.questions.values())),
                )
                results[label][name] = {}
                for kind, values in got.items():
                    gain = paired_difference(values, expected[name][kind], data.groups or None)
                    mean = sum(values.values()) / len(values)
                    before = sum(expected[name][kind].values()) / len(values)
                    results[label][name][kind] = {"pytorch": before, "ndcg@10": mean, "gain": vars(gain)}
                    print(f"{label} {name} {kind}: {before:.3f} -> {mean:.3f} "
                          f"{gain.mean:+.4f} [{gain.low:+.3f}, {gain.high:+.3f}]", flush=True)  # fmt: skip
                print(f"  {time.monotonic() - started:.0f} s", flush=True)
    sizes = {n: (out / f"{n}-trimmed-q4.gguf").stat().st_size for n in config["files"]}
    small = sum(sizes.values()) <= config["max_megabytes"] * 1e6
    good = all(r["vectors"]["gain"]["mean"] >= -config["max_loss"] for r in results["trimmed"].values())
    print(f"together {sum(sizes.values()) / 1e6:.2f} MB, passed: {small and good}")
    counts = {n: {"questions": len(d.questions), "documents": len(d.documents)} for n, d in sets.items()}
    write_report(args.report, config, sets=counts, bytes=sizes, pieces=pieces, results=results,
                 passed=small and good)  # fmt: skip


if __name__ == "__main__":
    main()
