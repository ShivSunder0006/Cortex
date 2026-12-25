"""Asks every generator the CortexBench questions, and compares each trimmed model with its original.

    python -m cortex_ml.evaluate.answer_baselines sources --config configs/answer_baselines.yaml
    python -m cortex_ml.evaluate.answer_baselines answer --config configs/answer_baselines.yaml

`sources` searches once and saves what every model gets to read, so all models see exactly the same.
`answer` can be stopped and started again: answers are saved per model in runs/answers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

import yaml

from cortex_ml.data.hub import model_folder
from cortex_ml.data.retrieval_sets import load_bench, read_jsonl
from cortex_ml.evaluate.answers import Expected, by_metric, contains, score_answer
from cortex_ml.evaluate.stats import mean_interval, paired_difference
from cortex_ml.generation.prompt import PROMPT_VERSION, SYSTEM, Source, messages
from cortex_ml.generation.server import llama_server
from cortex_ml.retrieval.text import chunk, clean, embedding_text
from cortex_ml.train.common import write_report

METRICS = ["correct", "false_answer", "false_refusal", "citation_precision", "citation_recall", "wrong_time"]


def choose(ranked: list[int], owners: list[str], texts: list[str], question: dict, count: int) -> list[int]:
    """The best passages, but always with the ones that hold the answer.

    This measures the generator alone. Mistakes of the search are measured in the search baselines.
    """
    needed = []
    for document in question["documents"]:
        own = [i for i in ranked if owners[i] == document] or [
            i for i, o in enumerate(owners) if o == document
        ]
        spellings = [s for group in question["required"] for s in group]
        holding = [i for i in own if any(contains(texts[i], s) for s in spellings)]
        needed.append((holding or own)[0])
    others = [i for i in ranked if i not in needed][: max(0, count - len(needed))]
    position = {passage: place for place, passage in enumerate(ranked)}
    return sorted([*needed, *others], key=lambda i: position.get(i, len(ranked)))


def find_sources(config: dict) -> None:
    from cortex_ml.evaluate.retrieval_baselines import CACHE, token_counter
    from cortex_ml.retrieval.dense import Embedder, EmbedderSpec, vector_search
    from cortex_ml.retrieval.fusion import fuse
    from cortex_ml.retrieval.keyword import KeywordIndex

    folder = Path(config["bench"])
    documents = read_jsonl(folder / "documents.jsonl")
    questions = read_jsonl(folder / "questions.jsonl")
    load_bench("bench", folder)  # Checks that every question names existing documents.
    count = token_counter(config["chunk_tokenizer"])
    pieces = [(d, c) for d in documents for c in chunk(clean(d["text"]), count)]
    owners = [d["id"] for d, _ in pieces]
    searched = [embedding_text(d["title"], c) for d, c in pieces]
    m = config["search_model"]
    spec = EmbedderSpec(
        m["name"], str(model_folder(m["name"], m["repo"], m["commit"])), m["pooling"], m["max_tokens"]
    )
    embedder = Embedder(spec)
    vectors = embedder.encode_cached(searched, CACHE)
    asked = embedder.encode_cached([q["text"] for q in questions], CACHE)
    dense = vector_search(asked, vectors, range(len(pieces)), 30)
    keywords = KeywordIndex(range(len(pieces)), searched)
    rows = []
    for question, near in zip(questions, dense, strict=True):
        ranked = fuse([keywords.search(question["text"], 30), near], 30)
        texts = [c.text for _, c in pieces]
        chosen = choose(ranked, owners, texts, question, config["sources"])
        shown = [Source(owners[i], pieces[i][0]["title"], pieces[i][0]["day"], texts[i]) for i in chosen]
        rows.append({"id": question["id"], "sources": [asdict(s) for s in shown]})
    file = folder / "sources.jsonl"
    file.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(rows)} questions, sources in {file}")


def answer_all(gguf: Path, prompts: dict[str, list], saved: Path, config: dict) -> dict[str, str]:
    done = {r["id"]: r["answer"] for r in read_jsonl(saved)} if saved.exists() else {}
    todo = [i for i in prompts if i not in done]
    if not todo:
        return done
    slots = config["slots"]
    options = ["-c", str(config["context"] * slots), "-np", str(slots), "-t", str(config["threads"])]
    started = time.monotonic()
    with llama_server(gguf, [*options, "--reasoning", "off", "--no-ui"]) as server:

        def ask(name: str) -> tuple[str, str]:
            reply = server.post(
                "/v1/chat/completions",
                messages=prompts[name],
                temperature=0,
                max_tokens=config["max_answer_tokens"],
            )
            return name, reply["choices"][0]["message"]["content"] or ""

        saved.parent.mkdir(parents=True, exist_ok=True)
        with saved.open("a", encoding="utf-8", newline="\n") as f, ThreadPoolExecutor(slots) as pool:
            for name, answer in pool.map(ask, todo):
                done[name] = answer
                f.write(json.dumps({"id": name, "answer": answer}, ensure_ascii=False) + "\n")
                f.flush()
    print(f"{gguf.name}: {len(todo)} answers in {time.monotonic() - started:.0f} s", flush=True)
    return done


def summarize(answers: dict[str, str], questions: dict[str, dict], sources: dict[str, list]) -> dict:
    scores = {}
    for name, q in questions.items():
        expected = Expected(q["required"], q["other_times"], frozenset(q["documents"]))
        scores[name] = score_answer(answers[name], [s["document"] for s in sources[name]], expected)
    groups = {name: q["thread"] for name, q in questions.items()}
    metrics = by_metric(scores)
    out: dict = {m: vars(mean_interval(metrics[m], groups)) for m in METRICS}
    kinds: dict[str, dict[str, float]] = {}
    for name, value in metrics["correct"].items():
        kinds.setdefault(questions[name]["type"], {})[name] = value
    out["correct_by_type"] = {k: vars(mean_interval(v, groups)) for k, v in sorted(kinds.items())}
    return out | {"scores": metrics["correct"]}


def table(config: dict, results: dict[str, dict], questions: dict[str, dict]) -> str:
    kinds = Counter(q["type"] for q in questions.values())
    lines = [
        "# Answer baselines on CortexBench",
        "",
        f"{len(questions)} questions, {config['sources']} sources each. The sources always include the "
        "answer if there is one, so this measures the generator and not the search. Brackets are 95% "
        "intervals. All values are percentages. Lower is better for the columns marked with *.",
        "",
        "| Model | File | Correct | False answer* | False refusal* | Citation precision | Citation recall "
        "| Wrong time* |",
        f"|---|---:|{'---:|' * len(METRICS)}",
    ]
    for name, r in results.items():
        main = r["correct"]
        cells = [f"{main['mean']:.1%} [{main['low']:.1%}, {main['high']:.1%}]".replace("%", "")]
        cells += [f"{r[m]['mean'] * 100:.1f}" for m in METRICS[1:]]
        lines.append(f"| {name} | {r['bytes'] / 1e6:.0f} MB | {' | '.join(cells)} |")
    lines += ["", "Correct answers by type of question:", "", f"| Model | {' | '.join(sorted(kinds))} |"]
    lines.append(f"|---|{'---:|' * len(kinds)}")
    for name, r in results.items():
        shares = [f"{v['mean'] * 100:.1f}" for v in r["correct_by_type"].values()]
        lines.append(f"| {name} | {' | '.join(shares)} |")
    trimmed = {n: r["change"] for n, r in results.items() if "change" in r}
    if trimmed:
        lines += ["", "Effect of trimming, in points of correct answers:", ""]
        lines += ["| Model | Change | Same answer text | Within 1 point |", "|---|---:|---:|---|"]
        for name, c in trimmed.items():
            span = f"{c['mean'] * 100:+.1f} [{c['low'] * 100:+.1f}, {c['high'] * 100:+.1f}]"
            lines.append(f"| {name} | {span} | {c['same_text']:.0%} | {'yes' if c['passes'] else 'no'} |")
    return "\n".join(lines) + "\n"


def answer(config: dict, only: list[str] | None, out: Path) -> None:
    folder = Path(config["bench"])
    questions = {q["id"]: q for q in read_jsonl(folder / "questions.jsonl")}
    sources = {r["id"]: r["sources"] for r in read_jsonl(folder / "sources.jsonl")}
    prompts = {
        name: messages(q["text"], q["asked_on"], [Source(**s) for s in sources[name]])
        for name, q in questions.items()
    }
    # Another prompt or another set of questions must never reuse old answers.
    key = hashlib.sha256(json.dumps([prompts, config["max_answer_tokens"]]).encode()).hexdigest()[:12]
    print(f"prompt version {PROMPT_VERSION}, answers in runs/answers/{key}", flush=True)
    results: dict[str, dict] = {}
    for name, gguf in config["models"].items():
        if only and name not in only:
            continue
        original = Path(gguf)
        texts = {}
        for label, file in {
            name: original,
            f"{name} trimmed": original.with_name(original.stem + "-trimmed.gguf"),
        }.items():
            texts[label] = answer_all(
                file, prompts, Path("runs/answers") / key / f"{file.stem}.jsonl", config
            )
            results[label] = summarize(texts[label], questions, sources) | {"bytes": file.stat().st_size}
        full, small = texts.values()
        groups = {n: q["thread"] for n, q in questions.items()}
        change = paired_difference(results[f"{name} trimmed"]["scores"], results[name]["scores"], groups)
        results[f"{name} trimmed"]["change"] = vars(change) | {
            "same_text": sum(full[q] == small[q] for q in questions) / len(questions),
            "passes": change.mean >= -0.01,
        }
    text = table(config, results, questions)
    print("\n" + text)
    if not only:
        for r in results.values():
            del r["scores"]
        write_report(out.with_suffix(".json"), config | {"prompt": SYSTEM}, results=results)
        out.with_suffix(".md").write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("action", choices=["sources", "answer"])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--bench", type=Path, help="another folder than the config names, for dry runs")
    parser.add_argument("--only", nargs="*", help="only these models, without writing a report")
    parser.add_argument("--out", type=Path, default=Path("reports/answers/baselines"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    if args.bench:
        config["bench"] = str(args.bench)
    if args.action == "sources":
        find_sources(config)
    else:
        answer(config, args.only, args.out)


if __name__ == "__main__":
    main()
