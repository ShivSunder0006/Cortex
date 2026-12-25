"""Builds one split of CortexBench.

    uv run --extra data python -m cortex_ml.data.bench.build --split dev --writer plain --out runs/bench-dry
    python -m cortex_ml.data.bench.build --split test --writer vllm --out runs/bench          (on Kaggle)

Finished documents are saved right away, so an interrupted run continues where it stopped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from pathlib import Path

import yaml

from cortex_ml.data.bench.plan import PlannedDocument, Question, plan_library
from cortex_ml.data.bench.values import Names
from cortex_ml.data.bench.write import (
    Model,
    plain_model,
    question_prompt,
    strip_wrapping,
    usable_rewrite,
    write_documents,
)

TOPICS = Path("configs/bench")
VERSION = "0.1"
SEED = 20261225
SQUAD_COMMIT = "3ffb306f725f7d2ce8394bc1873b24868140c412"
# Encyclopedia articles that only appear as distractors in one split.
DEV_ARTICLES = 10


@dataclass(frozen=True)
class BenchDocument:
    id: str
    library: str
    title: str
    day: str
    text: str
    origin: str


def load_plan(split: str) -> tuple[list[PlannedDocument], list[Question], dict[str, list[str]]]:
    names = Names(**yaml.safe_load((TOPICS / "names.yaml").read_text(encoding="utf-8")))
    documents, questions, names_of = [], [], {}
    for file in sorted((TOPICS / split).glob("*.yaml")):
        topic = yaml.safe_load(file.read_text(encoding="utf-8"))
        docs, asked = plan_library(file.stem, topic, names, SEED)
        documents += docs
        questions += asked
        names_of |= {thread: [thread, description] for thread, description in topic["threads"]}
    return documents, questions, names_of


def distractors(split: str) -> list[BenchDocument]:
    """Real encyclopedia text (SQuAD 2.0 validation, CC-BY-SA-4.0) that stands for saved web pages."""
    import pyarrow.parquet as pq

    from cortex_ml.data.hub import dataset_file

    file = dataset_file("rajpurkar/squad_v2", SQUAD_COMMIT, "squad_v2/validation-00000-of-00001.parquet")
    table = pq.read_table(file, columns=["title", "context"]).to_pydict()
    articles: dict[str, dict[str, None]] = {}
    for title, context in zip(table["title"], table["context"], strict=True):
        articles.setdefault(title.replace("_", " "), {})[context.strip()] = None
    rng = random.Random(SEED)
    order = sorted(articles)
    rng.shuffle(order)
    out = []
    for title in order[:DEV_ARTICLES] if split == "dev" else order[DEV_ARTICLES:]:
        paragraphs = list(articles[title])
        for n, start in enumerate(range(0, len(paragraphs), 3), 1):
            day = date(2025, 1, 5) + timedelta(days=rng.randrange(0, 480))
            slug = title.lower().replace(" ", "-")
            text = "\n\n".join(paragraphs[start : start + 3])
            out.append(
                BenchDocument(f"web-{slug}-{n}", "web", f"{title}, part {n}", day.isoformat(), text, "squad")
            )
    return out


def vllm_model(name: str) -> Model:
    from vllm import LLM, SamplingParams

    llm = LLM(model=name, max_model_len=4096, gpu_memory_utilization=0.92, dtype="half")
    sampling = SamplingParams(temperature=0.8, top_p=0.95, max_tokens=700)

    def reply(batch):
        out = llm.chat(batch, sampling, chat_template_kwargs={"enable_thinking": False})
        return [o.outputs[0].text for o in out]

    return reply


def rewrite_questions(
    questions: list[Question], names_of: dict[str, list[str]], model: Model
) -> list[Question]:
    """Gives every second question more natural wording. Rewrites that fail a check are not used."""
    chosen = [q for i, q in enumerate(questions) if i % 2]
    replies = [strip_wrapping(r).strip("\"' ") for r in model([question_prompt(q) for q in chosen])]
    better = {
        q.id: r for q, r in zip(chosen, replies, strict=True) if usable_rewrite(q, names_of[q.thread], r)
    }
    print(f"{len(better)} of {len(chosen)} rewritten questions are usable")
    return [replace(q, text=better.get(q.id, q.text)) for q in questions]


def write_jsonl(path: Path, rows: list) -> str:
    text = "".join(json.dumps(asdict(r), ensure_ascii=False) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8", newline="\n")
    return hashlib.sha256(text.encode()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--split", choices=["dev", "test"], required=True)
    parser.add_argument("--writer", choices=["plain", "vllm"], required=True)
    parser.add_argument("--model", default="Qwen/Qwen3-14B-AWQ")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int, help="write only this many documents, then print three of them")
    args = parser.parse_args()

    planned, questions, names_of = load_plan(args.split)
    folder = args.out / args.split
    folder.mkdir(parents=True, exist_ok=True)
    drafts = folder / f"accepted-{args.writer}.jsonl"
    done: dict[str, str] = {}
    if drafts.exists():
        done = {r["id"]: r["text"] for r in map(json.loads, drafts.read_text(encoding="utf-8").splitlines())}
    model = plain_model(planned) if args.writer == "plain" else vllm_model(args.model)

    with drafts.open("a", encoding="utf-8", newline="\n") as f:

        def accept(document: PlannedDocument, text: str) -> None:
            done[document.id] = text
            f.write(json.dumps({"id": document.id, "text": text}, ensure_ascii=False) + "\n")
            f.flush()

        failed = write_documents([d for d in planned if d.id not in done][: args.limit], model, accept)
    if args.limit:
        for name in list(done)[:3]:
            print(f"\n--- {name}\n{done[name]}")
        print(f"\n{len(done)} of {len(planned)} documents are written. Run without --limit for the rest.")
        return
    if failed:
        for name, reasons in failed.items():
            print(f"{name}: {reasons}")
        raise SystemExit(
            f"{len(failed)} documents never passed the checks. Run again, or change the topic file."
        )

    if args.writer != "plain":
        questions = rewrite_questions(questions, names_of, model)
    documents = [BenchDocument(d.id, d.library, d.title, d.day, done[d.id], "written") for d in planned]
    documents += distractors(args.split)
    manifest = {
        "name": "CortexBench",
        "version": VERSION,
        "split": args.split,
        "seed": SEED,
        "writer": args.model if args.writer == "vllm" else "plain",
        "license": "CC-BY-SA-4.0",
        "documents": len(documents),
        "distractors": sum(d.origin == "squad" for d in documents),
        "questions": dict(Counter(q.type for q in questions)),
        "sha256": {
            "documents.jsonl": write_jsonl(folder / "documents.jsonl", documents),
            "questions.jsonl": write_jsonl(folder / "questions.jsonl", questions),
        },
    }
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
