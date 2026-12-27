"""Chooses the small search model and the weight of the keywords, without using test questions.

python -m cortex_ml.evaluate.choose_embedder --config configs/embed_choice.yaml
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from cortex_ml.evaluate.choose_blend import choosing_set
from cortex_ml.evaluate.ranking import score_run
from cortex_ml.evaluate.retrieval_baselines import (
    document_run,
    hybrid_run,
    keyword_run,
    load_set,
    passages,
    token_counter,
    vector_run,
)
from cortex_ml.evaluate.stats import paired_difference
from cortex_ml.retrieval.dense import Embedder, EmbedderSpec
from cortex_ml.train.common import write_report

BENCH = "cortexbench-dev"


def choose(
    results: dict[str, dict[str, dict]], max_loss: float, close: float, smaller: dict | None = None
) -> str | None:
    """`results[candidate][set]` holds the score and the difference to keywords alone.

    A candidate must not lose more than `max_loss` on a public set. Those within `close` of the best score on
    our own questions count as equal there, and the public sets decide between them.

    `smaller` holds `models`, from small to large, and `allow`. The winner is replaced by the best candidate
    of the smallest model that stays within `allow` of it, on our own questions and on the public average.
    """
    allowed = {
        name: by_set
        for name, by_set in results.items()
        if all(r["gain"]["mean"] >= -max_loss for s, r in by_set.items() if s != BENCH)
    }
    if not allowed:
        return None
    best = max(by_set[BENCH]["ndcg@10"] for by_set in allowed.values())
    equal = {n: by_set for n, by_set in allowed.items() if by_set[BENCH]["ndcg@10"] >= best - close}

    def public(name: str) -> float:
        scores = [r["ndcg@10"] for s, r in allowed[name].items() if s != BENCH]
        return sum(scores) / len(scores)

    winner = max(equal, key=public)
    if smaller:
        near = [
            n
            for n, by_set in allowed.items()
            if by_set[BENCH]["ndcg@10"] >= allowed[winner][BENCH]["ndcg@10"] - smaller["allow"]
            and public(n) >= public(winner) - smaller["allow"]
        ]
        for model in smaller["models"]:
            if model == winner.partition("@")[0]:
                break
            if own := [n for n in near if n.partition("@")[0] == model]:
                return max(own, key=public)
    return winner


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=Path("reports/retrieval/embed-short/choice.json"))
    parser.add_argument("--only", nargs="*", help="only compute and keep the vectors of these models")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    base = yaml.safe_load(Path(config["base"]).read_text(encoding="utf-8"))
    sets = {BENCH: load_set(BENCH, base["datasets"][BENCH])}
    sets |= {n: choosing_set(n, base["datasets"][n], split) for n, split in config["splits"].items()}
    count = token_counter(base["chunk_tokenizer"])
    ready = {name: passages(data, count) for name, data in sets.items()}

    def vectors(name: str) -> dict[str, dict]:
        m = config["models"][name]
        embedder = Embedder(EmbedderSpec(name, m["path"], m["pooling"], m["max_tokens"]))
        return {n: vector_run(data, ready[n], embedder) for n, data in sets.items()}

    if args.only:
        for name in args.only:
            vectors(name)
            print(f"{name}: vectors ready", flush=True)
        return

    def scores(runs: dict[str, dict]) -> dict[str, dict[str, float]]:
        return {
            n: score_run(document_run(run, ready[n]), sets[n].qrels)["ndcg@10"] for n, run in runs.items()
        }

    keywords = {n: keyword_run(data, ready[n]) for n, data in sets.items()}
    alone = scores(keywords)

    def compared(name: str, by_set: dict[str, dict[str, float]]) -> dict[str, dict]:
        out = {}
        for n, values in by_set.items():
            gain = paired_difference(values, alone[n], sets[n].groups or None)
            out[n] = {"ndcg@10": sum(values.values()) / len(values), "gain": vars(gain)}
        print(f"{name}: " + ", ".join(f"{n} {r['ndcg@10']:.3f}" for n, r in out.items()), flush=True)
        return out

    others = {"keywords alone": compared("keywords alone", alone)}
    results = {}
    for name in config["models"]:
        found = vectors(name)
        others[f"{name}, vectors alone"] = compared(f"{name}, vectors alone", scores(found))
        for weight in config["keyword_weights"]:
            mixed = {n: hybrid_run(keywords[n], found[n], weight) for n in sets}
            results[f"{name}@{weight}"] = compared(f"{name}@{weight}", scores(mixed))
    chosen = choose(results, config["max_loss"], config["close"], config.get("smaller"))
    print(f"chosen: {chosen}")
    model, _, weight = (chosen or "").partition("@")
    sizes = {n: {"questions": len(d.questions), "documents": len(d.documents)} for n, d in sets.items()}
    write_report(
        args.report, config, sets=sizes, others=others, results=results, chosen=chosen,
        model=model or None, keyword_weight=float(weight) if weight else None,
    )  # fmt: skip


if __name__ == "__main__":
    main()
