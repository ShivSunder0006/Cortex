"""Chooses how much of a trained search model to blend with its stock model, without using test questions.

python -m cortex_ml.evaluate.choose_blend --config configs/teacher_blend.yaml
"""

from __future__ import annotations

import argparse
import random
from dataclasses import replace
from pathlib import Path

import yaml

from cortex_ml.data.hub import model_folder
from cortex_ml.data.retrieval_sets import RetrievalSet, load_beir
from cortex_ml.evaluate.ranking import score_run
from cortex_ml.evaluate.retrieval_baselines import (
    document_run,
    load_set,
    passages,
    token_counter,
    vector_run,
)
from cortex_ml.evaluate.stats import paired_difference
from cortex_ml.retrieval.dense import Embedder, EmbedderSpec
from cortex_ml.train.blend import blend
from cortex_ml.train.common import write_report


def sample_questions(data: RetrievalSet, amount: int, seed: int) -> RetrievalSet:
    names = sorted(data.questions)
    kept = sorted(random.Random(seed).sample(names, min(amount, len(names))))
    return replace(
        data, questions={q: data.questions[q] for q in kept}, qrels={q: data.qrels[q] for q in kept}
    )


def keep_documents(data: RetrievalSet, runs: list[dict[str, list[str]]], rivals: int) -> RetrievalSet:
    """Only the right documents and the first `rivals` of each run, in their old order."""
    kept = {d for judged in data.qrels.values() for d in judged}
    kept |= {d for run in runs for found in run.values() for d in found[:rivals]}
    return replace(data, documents={d: text for d, text in data.documents.items() if d in kept})


def choose(results: dict[str, dict[str, dict]], bench: str, max_loss: float) -> str | None:
    """`results[share][set]` holds the score and the difference to the stock model."""
    allowed = [
        share
        for share, by_set in results.items()
        if all(r["gain"]["mean"] >= -max_loss for name, r in by_set.items() if name != bench)
    ]
    return max(allowed, key=lambda share: results[share][bench]["ndcg@10"], default=None)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=Path("reports/retrieval/teacher/blend-choice.json"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    base = yaml.safe_load(Path(config["base"]).read_text(encoding="utf-8"))
    count = token_counter(base["chunk_tokenizer"])

    def embedder(name: str, folder: Path) -> Embedder:
        like = base["models"][config["stock"]]
        return Embedder(EmbedderSpec(name, str(folder), like["pooling"], like["max_tokens"]))

    source = base["models"][config["stock"]]
    stock_folder = model_folder(config["stock"], source["repo"], source["commit"])
    trained_folder = Path(base["models"][config["trained"]]["path"])
    ends = [embedder(config["stock"], stock_folder), embedder(config["trained"], trained_folder)]

    bench = "cortexbench-dev"
    sets = {bench: load_set(bench, base["datasets"][bench])}
    # The stock and trained models are scored on all documents, whose vectors are cached. Their first 10 are
    # always kept, so their nDCG@10 on the smaller sets is exactly the same.
    if config["rivals"] < 10:
        raise ValueError("rivals must be at least 10")
    searched = passages(sets[bench], count)
    end_runs = {bench: [document_run(vector_run(sets[bench], searched, e), searched) for e in ends]}
    for name, split in config["splits"].items():
        s = base["datasets"][name]
        test = load_beir(name, s["repo"], s["commit"], s["qrels_commit"])
        data = load_beir(name, s["repo"], s["commit"], s["qrels_commit"], split)
        if shared := data.questions.keys() & test.questions.keys():
            raise ValueError(f"{name}: {len(shared)} questions are also in the test split")
        texts = set(test.questions.values())
        ok = {q: t for q, t in data.questions.items() if t not in texts}
        data = replace(data, questions=ok, qrels={q: data.qrels[q] for q in ok})
        data = sample_questions(data, config["questions"], config["seed"])
        searched = passages(data, count)
        runs = [document_run(vector_run(data, searched, e), searched) for e in ends]
        end_runs[name] = runs
        sets[name] = keep_documents(data, runs, config["rivals"])
        print(
            f"{name}: {len(sets[name].questions)} questions, {len(sets[name].documents)} documents",
            flush=True,
        )

    def scores(model: Embedder) -> dict[str, dict[str, float]]:
        out = {}
        for name, data in sets.items():
            searched = passages(data, count)
            out[name] = score_run(document_run(vector_run(data, searched, model), searched), data.qrels)[
                "ndcg@10"
            ]
        return out

    def end_scores(which: int) -> dict[str, dict[str, float]]:
        return {name: score_run(end_runs[name][which], data.qrels)["ndcg@10"] for name, data in sets.items()}

    stock = end_scores(0)
    results: dict[str, dict[str, dict]] = {}

    def add(share: str, by_set: dict[str, dict[str, float]]) -> None:
        results[share] = {}
        for name, values in by_set.items():
            gain = paired_difference(values, stock[name], sets[name].groups or None)
            results[share][name] = {"ndcg@10": sum(values.values()) / len(values), "gain": vars(gain)}
            print(f"{share} {name}: {results[share][name]['ndcg@10']:.3f}, {gain}", flush=True)

    add("0", stock)
    add("1", end_scores(1))
    for share in config["shares"]:
        folder = Path(config["out"]) / f"share-{share}"
        if not (folder / "tokenizer.json").exists():
            blend(stock_folder, trained_folder, share, folder)
        add(str(share), scores(embedder(folder.name, folder)))
    chosen = choose(results, bench, config["max_loss"])
    print(f"chosen share: {chosen}")
    sizes = {n: {"questions": len(d.questions), "documents": len(d.documents)} for n, d in sets.items()}
    write_report(args.report, config, sets=sizes, results=results, chosen=chosen)


if __name__ == "__main__":
    main()
