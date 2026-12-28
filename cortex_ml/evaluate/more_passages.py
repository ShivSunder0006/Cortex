"""Does reading more passages than 4 give more correct answers? The rules are in the config.

    python -m cortex_ml.evaluate.more_passages --config configs/more_passages.yaml
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

import yaml

from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.evaluate.app_answers import SHOWN, judge, read_library
from cortex_ml.evaluate.short_answers import average, choose_careful_limits, compose
from cortex_ml.evaluate.stats import paired_difference
from cortex_ml.train.common import write_report


def folds(questions: dict[str, dict], count: int, seed: int) -> list[set[str]]:
    """Questions about the same topic stay together, because they share documents."""
    threads = sorted({(q["library"], q["thread"]) for q in questions.values()})
    random.Random(seed).shuffle(threads)
    place = {thread: i % count for i, thread in enumerate(threads)}
    return [
        {n for n, q in questions.items() if place[q["library"], q["thread"]] == i} for i in range(count)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("reports/app_answers/more_passages.json"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    base = yaml.safe_load(Path(config["base"]).read_text(encoding="utf-8"))
    questions = {q["id"]: q for q in read_jsonl(Path(base["bench"]) / "questions.jsonl")}
    groups = {n: q["thread"] for n, q in questions.items()}
    rows = read_library(base | {"passages": max(config["passages"])})
    parts = folds(questions, config["folds"], config["seed"])

    def cut(count: int) -> tuple[dict, dict]:
        """The first passages of a longer list are the same as those of a shorter one."""
        return {r["id"]: r["spans"][:count] for r in rows}, {r["id"]: r["sources"][:count] for r in rows}

    def scores(answers: dict[str, str], sources: dict) -> dict[str, dict[str, float]]:
        return judge([{"id": n, "sources": sources[n], "answer": answers[n]} for n in questions], questions)

    spans, sources = cut(base["passages"])
    today = scores(compose(spans, sources, *base["limits"]), sources)
    results = {"today": {k: average(today[k]) for k in (*SHOWN, "found")}}
    print("today", results["today"], flush=True)
    adopted = None
    for count in config["passages"]:
        spans, sources = cut(count)
        answers, limits = {}, []
        for part in parts:
            others = {n: q for n, q in questions.items() if n not in part}
            chosen = choose_careful_limits({n: spans[n] for n in others}, others, sources, config)
            limits.append(list(chosen))
            answers |= compose({n: spans[n] for n in part}, sources, *chosen)
        got = scores(answers, sources)
        gain = {k: vars(paired_difference(got[k], today[k], groups)) for k in ("correct", "strict")}
        passed = (
            gain["correct"]["low"] > 0
            and gain["strict"]["mean"] >= 0
            and average(got["false_answer"]) <= config["max_false_dev"]
        )
        results[str(count)] = {
            **{k: average(got[k]) for k in (*SHOWN, "found")}, "gain": gain, "limits_by_part": limits,
            "limits_all": list(choose_careful_limits(spans, questions, sources, config)),
            "seconds_3gb_phone": count * config["seconds_per_passage"], "passed": passed,
        }  # fmt: skip
        if passed and count > base["passages"] and adopted is None:
            adopted = count
        print(count, results[str(count)], flush=True)
    write_report(args.out, config, results=results, adopted=adopted)
    print(f"adopted: {adopted}")


if __name__ == "__main__":
    main()
