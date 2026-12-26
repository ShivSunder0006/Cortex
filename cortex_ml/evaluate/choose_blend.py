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


def sample_questions(data: RetrievalSet, amount: int | None, seed: int) -> RetrievalSet:
    names = sorted(data.questions)
    kept = sorted(random.Random(seed).sample(names, min(amount or len(names), len(names))))
    return replace(
        data, questions={q: data.questions[q] for q in kept}, qrels={q: data.qrels[q] for q in kept}
    )


def choosing_set(name: str, source: dict, split: str) -> RetrievalSet:
    """Questions of a public set that are not test questions, neither by number nor by text."""
    place = (name, source["repo"], source["commit"], source["qrels_commit"])
    test, data = load_beir(*place), load_beir(*place, split)
    texts = set(test.questions.values())
    ok = {q: t for q, t in data.questions.items() if q not in test.questions and t not in texts}
    return replace(data, questions=ok, qrels={q: data.qrels[q] for q in ok})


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
    parser.add_argument("--only", nargs="*", help="only compute and keep the vectors of these candidates")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    base = yaml.safe_load(Path(config["base"]).read_text(encoding="utf-8"))
    count = token_counter(base["chunk_tokenizer"])
    source = base["models"][config["stock"]]
    stock_folder = model_folder(config["stock"], source["repo"], source["commit"])
    trained = [config["trained"]] if isinstance(config["trained"], str) else config["trained"]
    trained_folders = {name: Path(base["models"][name]["path"]) for name in trained}

    def embedder(name: str, folder: Path) -> Embedder:
        return Embedder(EmbedderSpec(name, str(folder), source["pooling"], source["max_tokens"]))

    def candidate(name: str) -> Embedder:
        """`stock`, or the name of a trained model and its share, such as `teacher@0.75`."""
        if name == "stock":
            return embedder(config["stock"], stock_folder)
        model, share = name.split("@")
        if float(share) == 1:
            return embedder(model, trained_folders[model])
        folder = Path(config["out"]) / name.replace("@", "-share-")
        if not (folder / "tokenizer.json").exists():
            blend(stock_folder, trained_folders[model], float(share), folder)
        return embedder(folder.name, folder)

    bench = "cortexbench-dev"
    sets = {bench: load_set(bench, base["datasets"][bench])}
    for name, split in config["splits"].items():
        data = choosing_set(name, base["datasets"][name], split)
        data = sample_questions(data, config["questions"], config["seed"])
        if config["rivals"]:
            searched = passages(data, count)
            ends = [candidate("stock"), *(candidate(f"{t}@1") for t in trained)]
            runs = [document_run(vector_run(data, searched, e), searched) for e in ends]
            data = keep_documents(data, runs, config["rivals"])
        sets[name] = data
        print(f"{name}: {len(data.questions)} questions, {len(data.documents)} documents", flush=True)
    ready = {name: passages(data, count) for name, data in sets.items()}

    def scores(name: str) -> dict[str, dict[str, float]]:
        model = candidate(name)
        runs = {n: document_run(vector_run(data, ready[n], model), ready[n]) for n, data in sets.items()}
        return {n: score_run(run, sets[n].qrels)["ndcg@10"] for n, run in runs.items()}

    names = ["stock", *(f"{t}@{share}" for t in trained for share in config["shares"])]
    if args.only:
        for name in args.only:
            assert name in names, f"{name} is not one of {names}"
            scores(name)
            print(f"{name}: vectors ready", flush=True)
        return

    stock = scores("stock")
    results: dict[str, dict[str, dict]] = {}
    for candidate_name in names:
        by_set = stock if candidate_name == "stock" else scores(candidate_name)
        results[candidate_name] = {}
        for name, values in by_set.items():
            gain = paired_difference(values, stock[name], sets[name].groups or None)
            mean = sum(values.values()) / len(values)
            results[candidate_name][name] = {"ndcg@10": mean, "gain": vars(gain)}
            print(f"{candidate_name} {name}: {mean:.3f}, {gain}", flush=True)
    chosen = choose({n: r for n, r in results.items() if n != "stock"}, bench, config["max_loss"])
    print(f"chosen: {chosen}")
    sizes = {n: {"questions": len(d.questions), "documents": len(d.documents)} for n, d in sets.items()}
    folder = None
    if chosen:
        folder = Path(candidate(chosen).spec.path).as_posix()
    write_report(args.report, config, sets=sizes, results=results, chosen=chosen, folder=folder)


if __name__ == "__main__":
    main()
