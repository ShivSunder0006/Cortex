"""Chooses and scores CortexAnswer. The rules are in configs/train_answer.yaml.

    python -m cortex_ml.evaluate.short_answers held --config CONFIG --run answer-17m-lr5e-05
    python -m cortex_ml.evaluate.short_answers gate --config CONFIG
    python -m cortex_ml.evaluate.short_answers dev-gate --config configs/train_answer_notes.yaml

`held` scores one trained model on articles of SQuAD that were kept out of training. `gate` keeps the better
learning rate of each size, chooses the two limits on cortexbench-dev, and then scores each size once on
cortexbench-test. `dev-gate` follows the rules of the second attempt: the dev questions decide which model is
scored on the test questions, and whether any is.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import yaml

from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.evaluate.answers import Expected, abstained, contains, score_answer, without_citations, words
from cortex_ml.evaluate.stats import mean_interval, paired_difference
from cortex_ml.generation.spans import Span, answer_text, best_span, load_tokenizer, passage_text, windows
from cortex_ml.train.common import write_report


def f1(found: str, expected: list[str]) -> float:
    """Shared words, as in SQuAD 2.0. Without an expected answer, only an empty one is right."""
    if not expected:
        return float(not found)
    best = 0.0
    for answer in expected:
        a, b = Counter(words(found)), Counter(words(answer))
        shared = sum((a & b).values())
        if shared:
            best = max(best, 2 * shared / (a.total() + b.total()))
    return best


def least_for_f1(spans: list[Span], rows: list[dict]) -> float:
    """The score an answer needs so that the mean F1 is highest."""
    scores = np.array([s.score for s in spans])
    gain = np.array(
        [f1(s.text, r["answers"]) - f1("", r["answers"]) for s, r in zip(spans, rows, strict=True)]
    )
    order = np.argsort(-scores)
    return float(scores[order[int(np.cumsum(gain[order]).argmax())]])


def squad_scores(spans: list[Span], rows: list[dict], least: float) -> dict[str, float]:
    kinds: dict[str, list[float]] = {"all": []}
    for s, r in zip(spans, rows, strict=True):
        value = f1(s.text if s.score >= least else "", r["answers"])
        kinds["all"].append(value)
        kinds.setdefault(r["kind"], []).append(value)
    return {k: sum(v) / len(v) for k, v in kinds.items()}


class Reader:
    def __init__(self, folder: Path):
        import torch

        from cortex_ml.train.answerer import SpanModel

        self.tokenizer = load_tokenizer(str(folder / "tokenizer.json"))
        self.model = SpanModel.load(folder).to("cuda" if torch.cuda.is_available() else "cpu")

    def __call__(self, questions: list[str], passages: list[str]) -> list[Span]:
        from cortex_ml.train.answerer import marks

        parts = windows(self.tokenizer, questions, passages)
        found = iter(marks(self.model, [w for p in parts for w in p], self.tokenizer.token_to_id("[PAD]")))
        return [best_span(text, p, [next(found) for _ in p]) for text, p in zip(passages, parts, strict=True)]

    def squad(self, rows: list[dict]) -> list[Span]:
        return self(
            [r["question"] for r in rows],
            [passage_text(r["title"], r["text"], r.get("day", "")) for r in rows],
        )


def load_questions(folder: Path) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    questions = {q["id"]: q for q in read_jsonl(folder / "questions.jsonl")}
    return questions, {r["id"]: r["sources"] for r in read_jsonl(folder / "sources.jsonl")}


def read_all(reader: Reader, questions: dict[str, dict], sources: dict[str, list]) -> dict[str, list[Span]]:
    pairs = [(q, s) for q in questions for s in sources[q]]
    spans = iter(
        reader(
            [questions[q]["text"] for q, _ in pairs],
            [passage_text(s["title"], s["text"], s["day"]) for _, s in pairs],
        )
    )
    return {q: [next(spans) for _ in sources[q]] for q in questions}


def score(answers: dict[str, str], questions: dict[str, dict], sources: dict[str, list]) -> dict[str, dict]:
    """The usual metrics, and `strict`: correct, and no value from another time stands next to the answer."""
    out: dict[str, dict[str, float]] = {}
    for name, q in questions.items():
        expected = Expected(q["required"], q["other_times"], frozenset(q["documents"]))
        values = score_answer(answers[name], [s["document"] for s in sources[name]], expected)
        body = without_citations(answers[name])
        beside = any(contains(body, v) for v in q["other_times"])
        values["strict"] = values["correct"] * (not beside)
        if not abstained(answers[name]):
            values["words"] = float(len(words(body)))
        for metric, value in values.items():
            out.setdefault(metric, {})[name] = value
    return out


def average(values: dict[str, float]) -> float:
    return sum(values.values()) / len(values)


def compose(
    spans: dict[str, list[Span]],
    sources: dict[str, list],
    least: float,
    margin: float,
    newest: bool = False,
) -> dict:
    return {
        q: answer_text(s, [x["day"] for x in sources[q]], least, margin, newest) for q, s in spans.items()
    }


def choose_limits(spans: dict, questions: dict, sources: dict, config: dict) -> tuple[float, float]:
    """Most strictly correct answers. Among equals the smaller margin, then the higher limit."""
    options = [(least, margin) for least in config["least"] for margin in config["margin"]]
    return max(
        options,
        key=lambda o: (
            round(average(score(compose(spans, sources, *o), questions, sources)["strict"]), 6), -o[1], o[0],
        ),
    )  # fmt: skip


def choose_careful_limits(spans: dict, questions: dict, sources: dict, config: dict) -> tuple:
    """Most strictly correct answers among the settings that rarely answer what cannot be answered."""
    best = None
    for least in config["least"]:
        for margin in config["margin"]:
            for newest in config["newest"]:
                got = score(compose(spans, sources, least, margin, newest), questions, sources)
                wrong = average(got["false_answer"])
                # Without a careful setting, the most careful one is taken. It then fails later.
                careful = min(0.0, config["max_false_dev"] - wrong)
                key = (round(careful, 6), round(average(got["strict"]), 6), -margin, least)
                if best is None or key > best[0]:
                    best = (key, (least, margin, newest))
    return best[1]


def held(config: dict, run: str) -> None:
    folder, result = Path(config["output"]) / run, {}
    reader = Reader(folder / "model")
    for name in config.get("held", ["held.jsonl"]):
        rows = read_jsonl(Path(config["data"]) / name)[: config.get("limit")]
        spans = reader.squad(rows)
        least = least_for_f1(spans, rows)
        result[name] = {"f1": squad_scores(spans, rows, least), "least": least}
    if "held" not in config:
        result = result["held.jsonl"]
    (folder / "held.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(run, result, flush=True)


def gate(config: dict) -> None:
    out = Path(config["output"])
    trained: dict[str, dict[str, dict]] = {}
    for size in config["models"]:
        for lr in config["learning_rates"]:
            run = f"{size}-lr{lr:g}"
            trained.setdefault(size, {})[run] = json.loads((out / run / "held.json").read_text())
    bench = {split: load_questions(Path(config["bench"]) / split) for split in ("dev", "test")}
    questions, sources = bench["test"]
    groups = {n: q["thread"] for n, q in questions.items()}
    old = {r["id"]: r["answer"] for r in read_jsonl(Path(config["baseline"]))}
    baseline = score(old, questions, sources)
    validation = read_jsonl(Path(config["data"]) / "validation.jsonl")[: config.get("limit")]

    def summary(scores: dict[str, dict]) -> dict:
        kinds: dict[str, dict[str, float]] = {}
        for name, value in scores["correct"].items():
            kinds.setdefault(questions[name]["type"], {})[name] = value
        return {m: vars(mean_interval(v, groups)) for m, v in scores.items()} | {
            "correct_by_type": {k: average(v) for k, v in sorted(kinds.items())}
        }

    results: dict[str, dict] = {"smollm2-135m, untrained": summary(baseline)}
    for size, runs in trained.items():
        run = max(runs, key=lambda r: runs[r]["f1"]["all"])
        reader = Reader(out / run / "model")
        spans = read_all(reader, *bench["dev"])
        limits = choose_limits(spans, *bench["dev"], config)
        on_dev = score(compose(spans, bench["dev"][1], *limits), *bench["dev"])
        answers = compose(read_all(reader, questions, sources), sources, *limits)
        scores = score(answers, questions, sources)
        gains = {m: paired_difference(scores[m], baseline[m], groups) for m in ("correct", "strict")}
        results[size] = summary(scores) | {
            "run": run, "least": limits[0], "margin": limits[1],
            "dev": {m: average(v) for m, v in on_dev.items()},
            "gain": {m: vars(g) for m, g in gains.items()},
            "passed": all(g.above_zero for g in gains.values()),
            "squad_validation_f1": squad_scores(reader.squad(validation), validation, runs[run]["least"]),
        }  # fmt: skip
        lines = [json.dumps({"id": q, "answer": a}, ensure_ascii=False) + "\n" for q, a in answers.items()]
        (out / f"{size}-test-answers.jsonl").write_text("".join(lines), encoding="utf-8", newline="\n")
        print(f"{size}: {run}, limits {limits}, passed: {results[size]['passed']}", flush=True)
    write_report(out / "gate.json", config, held=trained, results=results)
    print(table(results))


def dev_gate(config: dict) -> None:
    out = Path(config["output"])
    bench = {split: load_questions(Path(config["bench"]) / split) for split in ("dev", "test")}
    groups = {s: {n: q["thread"] for n, q in bench[s][0].items()} for s in bench}
    old = {}
    for split, file in config["baseline"].items():
        answers = {r["id"]: r["answer"] for r in read_jsonl(Path(file))}
        old[split] = score(answers, *bench[split])

    def result(split: str, spans: dict, limits: tuple) -> tuple[dict, dict]:
        answers = compose(spans, bench[split][1], *limits)
        scores = score(answers, *bench[split])
        gains = {m: paired_difference(scores[m], old[split][m], groups[split]) for m in ("correct", "strict")}
        return summary(scores, split) | {"gain": {m: vars(g) for m, g in gains.items()}}, answers

    def summary(scores: dict, split: str) -> dict:
        kinds: dict[str, dict[str, float]] = {}
        for name, value in scores["correct"].items():
            kinds.setdefault(bench[split][0][name]["type"], {})[name] = value
        return {m: vars(mean_interval(v, groups[split])) for m, v in scores.items()} | {
            "correct_by_type": {k: average(v) for k, v in sorted(kinds.items())}
        }

    validation = read_jsonl(Path(config["data"]) / "validation.jsonl")[: config.get("limit")]
    readers, dev, limits = {}, {}, {}
    for run in [*config["small"], config["large"]]:
        readers[run] = Reader(out / run / "model")
        spans = read_all(readers[run], *bench["dev"])
        limits[run] = choose_careful_limits(spans, *bench["dev"], config)
        dev[run] = result("dev", spans, limits[run])[0]
        least = json.loads((out / run / "held.json").read_text())["held.jsonl"]["least"]
        dev[run]["squad_validation_f1"] = squad_scores(readers[run].squad(validation), validation, least)
        dev[run]["ready"] = (
            all(g["mean"] >= config["dev_lead"] for g in dev[run]["gain"].values())
            and dev[run]["false_answer"]["mean"] <= config["max_false_dev"]
        )
        print(f"{run}: limits {limits[run]}, ready for the test questions: {dev[run]['ready']}", flush=True)

    test: dict[str, dict] = {}

    def try_test(run: str) -> bool:
        if not dev[run]["ready"]:
            return False
        test[run], answers = result("test", read_all(readers[run], *bench["test"]), limits[run])
        test[run]["passed"] = (
            all(g["low"] > 0 for g in test[run]["gain"].values())
            and test[run]["false_answer"]["mean"] <= config["max_false_test"]
        )
        lines = [json.dumps({"id": q, "answer": a}, ensure_ascii=False) + "\n" for q, a in answers.items()]
        (out / f"{run}-test-answers.jsonl").write_text("".join(lines), encoding="utf-8", newline="\n")
        return test[run]["passed"]

    small = max(config["small"], key=lambda r: (dev[r]["ready"], dev[r]["strict"]["mean"]))
    passed = small if try_test(small) else None
    if not passed:
        try_test(config["large"])
    name = "smollm2-135m, untrained"
    dev = {name: summary(old["dev"], "dev")} | dev
    if test:
        test = {name: summary(old["test"], "test")} | test
    write_report(
        out / "gate.json", config, limits={k: list(v) for k, v in limits.items()}, small=small, passed=passed,
        dev=dev, test=test,
    )  # fmt: skip
    print("\nDev questions\n\n" + table(dev))
    print("Test questions\n\n" + table(test) if test else "Nothing was scored on the test questions.")
    print(f"ships: {passed}")


def table(results: dict[str, dict]) -> str:
    percent = lambda r: f"{r['mean'] * 100:.1f} [{r['low'] * 100:.1f}, {r['high'] * 100:.1f}]"  # noqa: E731
    lines = [
        "| Model | Correct | Strictly correct | Gain | Strict gain | False answers | False refusals | Words |"
    ]
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for name, r in results.items():
        gain = [percent(r["gain"][m]) if "gain" in r else "" for m in ("correct", "strict")]
        rest = [f"{r[m]['mean'] * 100:.1f}" for m in ("false_answer", "false_refusal")]
        size = f"{r['words']['mean']:.1f}" if "words" in r else ""
        lines.append(
            f"| {name} | {percent(r['correct'])} | {percent(r['strict'])} | "
            f"{' | '.join([*gain, *rest, size])} |"
        )
    kinds = list(next(iter(results.values()))["correct_by_type"])
    lines += ["", f"| Correct by type | {' | '.join(kinds)} |", f"|---|{'---:|' * len(kinds)}"]
    for name, r in results.items():
        lines.append(f"| {name} | {' | '.join(f'{r["correct_by_type"][k] * 100:.1f}' for k in kinds)} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("action", choices=["held", "gate", "dev-gate"])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    if args.action == "held":
        held(config, args.run)
    elif args.action == "gate":
        gate(config)
    else:
        dev_gate(config)


if __name__ == "__main__":
    main()
