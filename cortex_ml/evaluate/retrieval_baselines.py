"""Scores keyword, vector and hybrid search on the test sets, and writes one table per set.

    uv run --extra train --extra data python -m cortex_ml.evaluate.retrieval_baselines \\
        --config configs/retrieval_baselines.yaml

CortexBench has to be built first, see cortex_ml/data/bench/build.py. Vectors are cached in
runs/embeddings, so a repeated run only recomputes the scores.
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml

from cortex_ml.data.hub import model_folder
from cortex_ml.data.retrieval_sets import RetrievalSet, load_beir, load_bench
from cortex_ml.evaluate.ranking import METRICS, Run, score_run
from cortex_ml.evaluate.stats import mean_interval, paired_difference
from cortex_ml.retrieval.dense import Embedder, EmbedderSpec, vector_search
from cortex_ml.retrieval.fusion import fuse
from cortex_ml.retrieval.keyword import KeywordIndex
from cortex_ml.retrieval.text import chunk, clean, embedding_text
from cortex_ml.train.common import write_report

DEPTH = 100
CACHE = Path("runs/embeddings")
# A document can fill several places with its chunks, so more chunks are fetched than documents needed.
CHUNK_DEPTH = 5 * DEPTH


HYBRID = " + bm25"


def full_text(title: str, text: str) -> str:
    return f"{title}\n{text}" if title else text


@dataclass(frozen=True)
class Passages:
    """The texts that are searched, and the document each one comes from."""

    texts: list[str]
    owners: list[str]

    def best_documents(self, found: list[int]) -> list[str]:
        """Ranks documents by their best passage."""
        return list(dict.fromkeys(self.owners[i] for i in found))[:DEPTH]


def passages(data: RetrievalSet, count: Callable[[str], int]) -> Passages:
    if not data.chunked:
        return Passages([full_text(d.title, d.text) for d in data.documents.values()], list(data.documents))
    pairs = [
        (embedding_text(d.title, piece), name)
        for name, d in data.documents.items()
        for piece in chunk(clean(d.text), count)
    ]
    return Passages([text for text, _ in pairs], [name for _, name in pairs])


# Rankings of passages by their position in `Passages.texts`, for each question.
PassageRun = dict[str, list[int]]


def keyword_run(data: RetrievalSet, searched: Passages) -> PassageRun:
    index = KeywordIndex(range(len(searched.texts)), searched.texts)
    return {q: index.search(text, CHUNK_DEPTH) for q, text in data.questions.items()}


def vector_run(data: RetrievalSet, searched: Passages, embedder: Embedder) -> PassageRun:
    documents = embedder.encode_cached(searched.texts, CACHE)
    prefix = embedder.spec.query_prefix
    questions = embedder.encode_cached([prefix + q for q in data.questions.values()], CACHE)
    found = vector_search(questions, documents, range(len(searched.texts)), CHUNK_DEPTH)
    return dict(zip(data.questions, found, strict=True))


def hybrid_run(keywords: PassageRun, vectors: PassageRun, keyword_weight: float = 1.0) -> PassageRun:
    # The app fuses the top 30 of each. Here 100, because the metrics look at up to 100 results.
    weights = (keyword_weight, 1.0)
    return {q: fuse([keywords[q], vectors[q]], CHUNK_DEPTH, DEPTH, weights) for q in keywords}


def document_run(run: PassageRun, searched: Passages) -> Run:
    return {q: searched.best_documents(found) for q, found in run.items()}


def summarize(runs: dict[str, Run], data: RetrievalSet, reference: str) -> dict[str, dict]:
    scores = {name: score_run(run, data.qrels) for name, run in runs.items()}
    groups = data.groups or None
    out = {}
    for name, by_metric in scores.items():
        out[name] = {m: vars(mean_interval(v, groups)) for m, v in by_metric.items()}
        if name != reference:
            gain = paired_difference(by_metric["ndcg@10"], scores[reference]["ndcg@10"], groups)
            out[name]["ndcg@10_gain"] = vars(gain) | {"above_zero": gain.above_zero}
        vectors_only = name.removesuffix(HYBRID)
        if vectors_only != name:
            gain = paired_difference(by_metric["ndcg@10"], scores[vectors_only]["ndcg@10"], groups)
            out[name]["ndcg@10_gain_over_vectors"] = vars(gain) | {"above_zero": gain.above_zero}
        if data.types:
            of_type: dict[str, dict[str, float]] = {}
            for q, value in by_metric["ndcg@10"].items():
                of_type.setdefault(data.types[q], {})[q] = value
            out[name]["ndcg@10_by_type"] = {t: vars(mean_interval(v, groups)) for t, v in of_type.items()}
    return out


def table(name: str, data: RetrievalSet, results: dict[str, dict], reference: str) -> str:
    lines = [
        f"# Search baselines: {name}",
        "",
        f"{len(data.documents):,} documents, {len(data.qrels):,} questions. Brackets are 95% intervals. "
        f"The last two columns are paired differences in nDCG@10: to `{reference}`, and for hybrid search "
        "to the same model without keywords.",
        "",
        f"| System | {' | '.join(METRICS)} | Against {reference} | Against vectors alone |",
        f"|---|{'---:|' * (len(METRICS) + 2)}",
    ]
    for system, r in sorted(results.items(), key=lambda item: -item[1]["ndcg@10"]["mean"]):
        main = r["ndcg@10"]
        cells = [f"{main['mean']:.3f} [{main['low']:.3f}, {main['high']:.3f}]"]
        cells += [f"{r[m]['mean']:.3f}" for m in METRICS if m != "ndcg@10"]
        for gain in (r.get("ndcg@10_gain"), r.get("ndcg@10_gain_over_vectors")):
            cells.append(f"{gain['mean']:+.3f} [{gain['low']:+.3f}, {gain['high']:+.3f}]" if gain else "")
        lines.append(f"| {system} | {' | '.join(cells)} |")
    if data.types:
        types = sorted(set(data.types.values()))
        lines += ["", "nDCG@10 by type of question:", "", f"| System | {' | '.join(types)} |"]
        lines.append(f"|---|{'---:|' * len(types)}")
        for system, r in results.items():
            lines.append(
                f"| {system} | {' | '.join(f'{r["ndcg@10_by_type"][t]["mean"]:.3f}' for t in types)} |"
            )
    return "\n".join(lines) + "\n"


def load_set(name: str, source: dict) -> RetrievalSet:
    if "folder" in source:
        return load_bench(name, Path(source["folder"]))
    return load_beir(name, source["repo"], source["commit"], source["qrels_commit"])


def token_counter(source: dict) -> Callable[[str], int]:
    from tokenizers import Tokenizer

    folder = model_folder(source["name"], source["repo"], source["commit"])
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.no_truncation()
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False).ids)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--datasets", nargs="*")
    parser.add_argument("--models", nargs="*")
    parser.add_argument("--out", type=Path, default=Path("reports/retrieval"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    reference = config["reference"]

    sets = {}
    for name, source in config["datasets"].items():
        if args.datasets and name not in args.datasets:
            continue
        if not args.datasets and "folder" in source and not Path(source["folder"]).exists():
            print(f"{name}: skipped, {source['folder']} is not built yet")
            continue
        sets[name] = load_set(name, source)
    count = token_counter(config["chunk_tokenizer"])
    searched = {name: passages(data, count) for name, data in sets.items()}
    found = {name: {"bm25": keyword_run(data, searched[name])} for name, data in sets.items()}
    for name, m in config["models"].items():
        if args.models and name not in args.models:
            continue
        # `path` is a model we trained, the others are downloaded.
        folder = Path(m["path"]) if "path" in m else model_folder(name, m["repo"], m["commit"])
        spec = EmbedderSpec(name, str(folder), m["pooling"], m["max_tokens"], m.get("query_prefix", ""))
        embedder = Embedder(spec)
        for set_name, data in sets.items():
            started = time.monotonic()
            dense = vector_run(data, searched[set_name], embedder)
            found[set_name][name] = dense
            found[set_name][name + HYBRID] = hybrid_run(
                found[set_name]["bm25"], dense, m.get("keyword_weight", 1.0)
            )
            print(f"{set_name}: {name} in {time.monotonic() - started:.0f} s", flush=True)

    for name, data in sets.items():
        runs = {system: document_run(run, searched[name]) for system, run in found[name].items()}
        results = summarize(runs, data, reference)
        text = table(name, data, results, reference)
        print("\n" + text)
        write_report(args.out / f"{name}.json", config, documents=len(data.documents), results=results)
        (args.out / f"{name}.md").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
