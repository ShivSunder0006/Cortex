"""Builds the synthetic notes that search and answer models are trained on.

    python -m cortex_ml.data.notes.build topics --out data/notes --shard 0/2       once per GPU, together
    python -m cortex_ml.data.notes.build join --out data/notes                     once
    python -m cortex_ml.data.notes.build write --out data/notes --shard 0/2        once per GPU
    python -m cortex_ml.data.notes.build finish --out data/notes                   once

Everything is saved right away, so an interrupted step continues where it stopped. `finish` drops whatever
is also in a test set or uses a name from CortexBench, and writes reports/data/notes.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import time
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import yaml

from cortex_ml.data.bench.build import TOPICS as BENCH_TOPICS
from cortex_ml.data.bench.values import Names
from cortex_ml.data.bench.write import problems, strip_wrapping
from cortex_ml.data.notes.plan import TOPIC, check_topic, plan_library
from cortex_ml.data.notes.write import (
    Writer,
    check_prompt,
    confirmed,
    list_prompt,
    note_problems,
    note_prompt,
    question_prompt,
    split_title,
    strings,
    topic_prompt,
    usable_question,
)
from cortex_ml.evaluate.answers import words
from cortex_ml.train.common import write_report

CONFIG = Path("configs/synthetic_notes.yaml")
LETTERS = "ABCDEFGHIJKLMNOPRSTUVWZ"
NAME_LISTS = {
    "first_names": "first names from many countries, women and men",
    "last_names": "family names from many countries",
    "company_words": "invented one-word company names",
}


def vllm_writer(name: str) -> Writer:
    from vllm import LLM, SamplingParams
    from vllm.sampling_params import StructuredOutputsParams

    # JSON without spaces and line breaks takes about half the tokens.
    compact = {"backend": "xgrammar", "disable_any_whitespace": True}
    llm = LLM(model=name, max_model_len=6144, gpu_memory_utilization=0.92, dtype="half",
              structured_outputs_config=compact)  # fmt: skip

    def write(batch, schema, longest):
        shape = StructuredOutputsParams(json=schema) if schema else None
        sampling = SamplingParams(temperature=0.8, top_p=0.95, max_tokens=longest, structured_outputs=shape)
        out = llm.chat(batch, sampling, chat_template_kwargs={"enable_thinking": False})
        return [o.outputs[0].text for o in out]

    return write


def bench_names() -> set[str]:
    """Every invented name in CortexBench: threads, people, companies and towns."""
    lists = yaml.safe_load((BENCH_TOPICS / "names.yaml").read_text(encoding="utf-8"))
    names = {n for key, some in lists.items() if key != "company_kinds" for n in some}
    for file in BENCH_TOPICS.glob("*/*.yaml"):
        names |= {t[0] for t in yaml.safe_load(file.read_text(encoding="utf-8"))["threads"]}
    return names


def bench_name_pattern() -> re.Pattern:
    """Finds the names as whole words with their capitals, so "a quill pen" is fine and "Ada Quill" is not."""
    return re.compile(
        r"\b(?:" + "|".join(sorted(map(re.escape, bench_names()), key=len, reverse=True)) + r")\b"
    )


def _items(reply: str) -> list[str]:
    try:
        return [i.strip(" .") for i in json.loads(reply)["items"] if i.strip(" .")]
    except (json.JSONDecodeError, KeyError, TypeError):
        return []  # A reply that was cut off.


def make_names(config: dict, writer: Writer, file: Path) -> None:
    """Names of people and companies, and the areas of life that topics are invented for."""
    banned = {n.lower() for n in bench_names()}
    names = {}
    for key, what in NAME_LISTS.items():
        replies = writer([list_prompt(what, 12, letter) for letter in LETTERS], strings(8, 12), 400)
        found = dict.fromkeys(i for r in replies for i in _items(r) if re.fullmatch(r"[A-Z][a-z]{2,13}", i))
        names[key] = [n for n in found if n.lower() not in banned]
    names["company_kinds"] = _items(
        writer([list_prompt("words that come last in a company name", 12)], strings(8, 12), 300)[0]
    )
    # A name must never be a person and a company at once.
    people = {*names["first_names"], *names["last_names"]}
    names["company_words"] = [n for n in names["company_words"] if n not in people]
    names["last_names"] = [n for n in names["last_names"] if n not in names["first_names"]]
    sizes = {k: len(v) for k, v in names.items()}
    print(f"names: {sizes}", flush=True)
    if min(sizes[k] for k in NAME_LISTS) < 40 or not names["company_kinds"]:
        raise SystemExit("The model gave too few names.")

    what = "jobs, hobbies, club duties, courses and family duties about which people keep detailed notes"
    replies = writer([list_prompt(what, 15, letter) for letter in LETTERS], strings(10, 15), 500)
    areas = dict.fromkeys(i.lower() for r in replies for i in _items(r))
    allowed = [a for a in areas if not any(f in a for f in config["forbidden_areas"])]
    random.Random(config["seed"]).shuffle(allowed)
    print(
        f"{len(allowed)} areas, {len(areas) - len(allowed)} dropped as too close to CortexBench", flush=True
    )
    # Renamed when complete, because the other GPU waits for this file.
    unfinished = file.with_suffix(".tmp")
    unfinished.write_text(
        json.dumps({"names": names, "areas": allowed[: config["areas"]]}, indent=1, ensure_ascii=False),
        "utf-8",
    )
    unfinished.replace(file)


def make_topics(config: dict, writer: Writer, folder: Path, shard: str, patience: float = 1800) -> None:
    """One GPU's share of the topics. The first GPU also makes the names, and the others wait for them."""
    part, of = map(int, shard.split("/"))
    names_file = folder / "names.json"
    if part == 0 and not names_file.exists():
        make_names(config, writer, names_file)
    deadline = time.monotonic() + patience
    while not names_file.exists():
        if time.monotonic() >= deadline:
            raise SystemExit("The first GPU did not finish the names.")
        time.sleep(min(5, patience))
    areas = json.loads(names_file.read_text(encoding="utf-8"))["areas"][part::of]

    file = folder / f"topics-{part}.jsonl"
    done = saved_rows(file)
    threads = {name.lower() for t in done for name, _ in t["threads"]}
    finished = {t["area"] for t in done}
    # A few extra, because two GPUs may invent the same project name.
    enough = -(-config["libraries"] // of) + (4 if of > 1 else 0)
    pattern, kinds, usable = bench_name_pattern(), Counter(), len(done)
    # A topic the checks refuse is invented again with the reason, after all other areas.
    queue = [(area, "", 1) for area in areas if area not in finished]
    with file.open("a", encoding="utf-8", newline="\n") as f:
        while queue and usable < enough:
            batch, queue = queue[: config["topics_at_once"]], queue[config["topics_at_once"] :]
            replies = writer([topic_prompt(area, why) for area, why, _ in batch], TOPIC, 2200)
            for (area, _, attempt), reply in zip(batch, replies, strict=True):
                try:
                    topic, why = check_topic(json.loads(reply))
                except json.JSONDecodeError:
                    topic, why = None, "It was too long"
                if topic is not None:
                    own = {name.lower() for name, _ in topic["threads"]}
                    if pattern.search(json.dumps(topic, ensure_ascii=False)):
                        topic, why = None, "Use other names"
                    elif own & threads:
                        topic, why = None, "Use more unusual project names"
                if topic is None:
                    kinds.update(reason.split(":")[0] for reason in why.split("; "))
                    if attempt < 3:
                        queue.append((area, why, attempt + 1))
                    continue
                threads |= own
                usable += 1
                f.write(json.dumps({"area": area, **topic}, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{usable} of {enough} topics are usable", flush=True)
    print(f"why topics were refused: {dict(kinds)}", flush=True)


def join_topics(folder: Path) -> None:
    """Puts the shares of all GPUs into topics.json. A project name that is used twice is dropped."""
    file = folder / "topics.json"
    if file.exists():  # Libraries already written depend on its order.
        print(f"{file} exists")
        return
    names = json.loads((folder / "names.json").read_text(encoding="utf-8"))["names"]
    topics, threads = [], set()
    for topic in (t for part in sorted(folder.glob("topics-*.jsonl")) for t in saved_rows(part)):
        own = {name.lower() for name, _ in topic["threads"]}
        if not own & threads:
            threads |= own
            topics.append(topic)
    file.write_text(json.dumps({"names": names, "topics": topics}, indent=1, ensure_ascii=False), "utf-8")
    print(f"{len(topics)} topics")


def write_libraries(group: list[tuple[str, dict]], names: Names, config: dict, writer: Writer) -> list[dict]:
    """Notes and questions of a few people at once, with counts of what was lost on the way."""
    plans = {name: plan_library(name, topic, names, config["seed"]) for name, topic in group}
    by_id = {d.id: d for documents, _ in plans.values() for d in documents}
    todo: dict[str, list[str]] = {i: [] for i in by_id}
    notes: dict[str, dict] = {}
    calls: Counter[str] = Counter()
    for _ in range(config["note_attempts"]):
        if not todo:
            break
        replies = writer([note_prompt(by_id[i], why) for i, why in todo.items()], None, 600)
        for i, reply in zip(list(todo), replies, strict=True):
            library, text = by_id[i].library, strip_wrapping(reply)
            calls[library] += 1
            if found := note_problems(by_id[i], text) + problems(by_id[i], text):
                todo[i] = found
                continue
            title, body = split_title(text)
            notes[i] = {"id": i, "library": library, "title": title, "day": by_id[i].day, "text": body}
            del todo[i]

    descriptions = {(name, t): d for name, topic in group for t, d in topic["threads"]}
    asks = [a for _, asked in plans.values() for a in asked]
    possible = [a for a in asks if all(d in notes for d in a.context)]
    replies = writer([question_prompt(a, descriptions[a.library, a.thread]) for a in possible], None, 80)
    written, seen = [], set()
    for a, reply in zip(possible, replies, strict=True):
        text = strip_wrapping(reply).strip("\"' ")
        if usable_question(a, text) and text.lower() not in seen:
            seen.add(text.lower())
            written.append((a, text))
    replies = writer([check_prompt(a, t, [notes[d] for d in a.context]) for a, t in written], None, 80)
    kept, failed = [], []
    for (a, text), reply in zip(written, replies, strict=True):
        row = {
            "id": a.id, "library": a.library, "type": a.type, "style": a.style, "text": text,
            "asked_on": a.asked_on, "required": a.required, "other_times": a.other_times,
            "documents": a.documents, "other_time_documents": a.other_time_documents,
        }  # fmt: skip
        (kept if confirmed(a, strip_wrapping(reply)) else failed).append(row | {"reply": reply.strip()})

    rows = []
    for name, topic in group:
        own = lambda items, name=name: [x for x in items if x["library"] == name]  # noqa: E731
        counts = {"notes planned": len(plans[name][0]), "notes": len(own(notes.values())),
                  "note replies": calls[name], "questions planned": len(plans[name][1]),
                  "with all notes": sum(a.library == name for a in possible),
                  "usable wording": sum(a.library == name for a, _ in written),
                  "confirmed": len(own(kept))}  # fmt: skip
        rejected = {i: why for i, why in todo.items() if by_id[i].library == name}
        rows.append({"library": name, "area": topic.get("area"), "notes": own(notes.values()),
                     "questions": own(kept), "failed": own(failed)[:10], "rejected": rejected,
                     "counts": counts})  # fmt: skip
    return rows


def saved_rows(file: Path) -> list[dict]:
    """What is saved so far. A last line that was cut off when the session ended is removed."""
    if not file.exists():
        return []
    lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines.pop()
        file.write_text("".join(lines), encoding="utf-8", newline="\n")
    return [json.loads(line) for line in lines]


def write_shard(config: dict, writer: Writer, folder: Path, shard: str, limit: int | None) -> None:
    part, of = map(int, shard.split("/"))
    saved = json.loads((folder / "topics.json").read_text(encoding="utf-8"))
    names = Names(**saved["names"], towns=[])
    libraries = [(f"n{i:03d}", t) for i, t in enumerate(saved["topics"][: config["libraries"]])]
    file = folder / f"libraries-{part}.jsonl"
    done = {r["library"] for r in saved_rows(file)}
    todo = [item for item in libraries[part::of][:limit] if item[0] not in done]
    started, size = time.monotonic(), config["at_once"]
    with file.open("a", encoding="utf-8", newline="\n") as f:
        for start in range(0, len(todo), size):
            rows = write_libraries(todo[start : start + size], names, config, writer)
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
            f.flush()
            new = start + len(rows)
            each = (time.monotonic() - started) / new / 60
            sums = [sum(r["counts"][k] for r in rows) for k in ("notes", "confirmed")]
            print(f"{new} of {len(todo)} libraries. Last ones: {sums[0]} notes, {sums[1]} questions. "
                  f"About {each * (len(todo) - new):.0f} min left", flush=True)  # fmt: skip


def write_lines(file: Path, rows: Iterable[dict]) -> str:
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    file.write_text(text, encoding="utf-8", newline="\n")
    return hashlib.sha256(text.encode()).hexdigest()


def finish(config: dict, folder: Path, report: Path) -> None:
    from cortex_ml.data.leakage import load_test_content

    rows = [r for file in sorted(folder.glob("libraries-*.jsonl")) for r in saved_rows(file)]
    pattern, test = bench_name_pattern(), load_test_content()
    dropped: Counter[str] = Counter()
    notes: dict[str, dict] = {}
    for note in (n for r in rows for n in r["notes"]):
        if pattern.search(f"{note['title']} {note['text']}"):
            dropped["note with a CortexBench name"] += 1
        elif test.leak("", note["text"]):
            dropped["note found in a test set"] += 1
        else:
            notes[note["id"]] = note
    questions = []
    for q in (q for r in rows for q in r["questions"]):
        if not {*q["documents"], *q["other_time_documents"]} <= notes.keys():
            dropped["question without its note"] += 1
        elif pattern.search(q["text"]):
            dropped["question with a CortexBench name"] += 1
        elif test.leak(q["text"], ""):
            dropped["question found in a test set"] += 1
        else:
            questions.append({k: v for k, v in q.items() if k != "reply"})
    if not questions:
        raise SystemExit("No question is left.")
    remaining = sum(bool(test.leak(q["text"], "")) for q in questions)
    remaining += sum(bool(test.leak("", n["text"])) for n in notes.values())

    # How much of a question can be found by its words alone. Indirect questions should score much lower.
    shared: dict[str, list[float]] = {"direct": [], "indirect": []}
    for q in questions:
        if q["documents"]:
            asked = {w for w in words(q["text"]) if len(w) > 3}
            found = {w for d in q["documents"] for w in words(f"{notes[d]['title']} {notes[d]['text']}")}
            shared[q["style"]].append(len(asked & found) / max(1, len(asked)))
    counts: Counter[str] = Counter()
    for r in rows:
        counts.update(r["counts"])
    facts = {
        "libraries": len(rows), "notes": len(notes), "questions": len(questions),
        "by_type": dict(Counter(q["type"] for q in questions)),
        "by_style": dict(Counter(q["style"] for q in questions)),
        "question_words_in_note": {k: round(sum(v) / len(v), 3) for k, v in shared.items() if v},
        "steps": dict(counts), "dropped": dict(dropped),
        "sha256": {"notes.jsonl": write_lines(folder / "notes.jsonl", notes.values()),
                   "questions.jsonl": write_lines(folder / "questions.jsonl", questions)},
    }  # fmt: skip
    write_report(report, config, checked_against=test.sets, remaining_leaks=remaining, **facts)
    print(json.dumps(facts, indent=1))
    if remaining:
        raise SystemExit(f"{remaining} examples from test sets are still in the training data")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("step", choices=["topics", "join", "write", "finish"])
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--out", type=Path, default=Path("data/notes"))
    parser.add_argument("--shard", default="0/1", help="which part to write, for example 0/2 and 1/2")
    parser.add_argument("--limit", type=int, help="write only this many libraries")
    parser.add_argument("--report", type=Path, default=Path("reports/data/notes.json"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    if args.step == "finish":
        finish(config, args.out, args.report)
        return
    if args.step == "join":
        join_topics(args.out)
        return
    if args.step == "topics" and (args.out / "topics.json").exists():
        print("topics.json exists")
        return
    writer = vllm_writer(config["writer"])
    if args.step == "topics":
        make_topics(config, writer, args.out, args.shard)
    else:
        write_shard(config, writer, args.out, args.shard, args.limit)


if __name__ == "__main__":
    main()
