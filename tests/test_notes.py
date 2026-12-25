"""The synthetic notes: planning, the checks on what the model writes, and the whole run with a fake model."""

import json
import random
import re
from collections import Counter

import pytest
import yaml

from cortex_ml.data.bench.values import Names
from cortex_ml.data.leakage import TestContent
from cortex_ml.data.notes import build
from cortex_ml.data.notes.plan import check_topic, plan_library, usable_fact, usable_topic
from cortex_ml.data.notes.write import MISSING, confirmed, note_problems, usable_question


def fact(detail, kind, unit="", low=0, high=0, options=()):
    return {
        "detail": detail,
        "kind": kind,
        "unit": unit,
        "low": low,
        "high": high,
        "options": list(options),
    }


RAW = {
    "persona": "the secretary of a chess club",
    "projects": [
        {"name": f"{a} {b}", "description": f"the {c} tournament for {d} players"}
        for a, b, c, d in [
            ("Silver", "Knight", "winter", "young"), ("Open", "Harbour", "summer", "retired"),
            ("Quiet", "Rook", "evening", "new"), ("Golden", "Pawn", "yearly", "expert"),
            ("Long", "Diagonal", "monthly", "school"), ("Last", "Bishop", "weekend", "club"),
        ]
    ],
    "fixed_facts": [
        fact("board material", "choice", options=["maple", "walnut", "vinyl", "marble", "bamboo"]),
        fact("hall booking code", "code"), fact("prize money", "money", low=200, high=4000),
        fact("number of chairs", "number", "chairs", 20, 400), fact("start time", "time"),
        fact("usual playing day", "weekday"),
    ],
    "changing_facts": [
        fact("entry fee", "money", low=10, high=300), fact("final date", "date"),
        fact("registered players", "number", "players", 15, 500),
    ],
    "person_role": "arbiter",
    "person_facts": [fact("locker code", "code"), fact("free weekday", "weekday")],
    "company_role": "clock supplier",
    "company_facts": [fact("customer code", "code"), fact("delivery time", "time")],
    "never_recorded": ["the live stream link", "the menu", "the parking rules"],
}  # fmt: skip
NAMES = Names(
    [f"Fi{a}{b}" for a in "abcdefgh" for b in "klmnop"], [f"La{a}{b}" for a in "abcdefgh" for b in "klmnop"],
    [f"Co{a}{b}" for a in "abcdefgh" for b in "klmnop"], ["Group", "Trade"], [],
)  # fmt: skip


@pytest.fixture(scope="module")
def planned():
    return plan_library("n000", usable_topic(RAW), NAMES, 1)


def test_question_mix_matches_the_plan(planned):
    documents, asks = planned
    assert (len(documents), len(asks)) == (42, 120)
    shares = {k: n / len(asks) for k, n in Counter(a.type for a in asks).items()}
    assert shares == {"multi": 0.35, "updated": 0.2, "temporal": 0.15, "single": 0.15, "unanswerable": 0.15}
    assert Counter(a.style for a in asks) == {"direct": 60, "indirect": 60}


def test_answers_are_in_the_right_notes_and_nowhere_else(planned):
    documents, asks = planned
    for a in asks:
        for spellings in a.required:
            holding = {d.id for d in documents for s in d.statements for v in s.values if v.text in spellings
                       or set(spellings) & set(v.spellings)}  # fmt: skip
            same_thread = {i for i in holding if i[:-1] == a.id.split("-q")[0]}
            if not a.about.startswith("the date of the note"):
                assert same_thread & set(a.documents)
        assert not set(a.documents) & set(a.other_time_documents)
    assert all(a.documents == [] and len(a.context) == 5 for a in asks if a.type == "unanswerable")


def test_old_and_new_values_are_in_time_order(planned):
    documents, asks = planned
    day = {d.id: d.day for d in documents}
    for a in asks:
        if a.type == "updated":
            assert all(day[old] < day[a.documents[0]] for old in a.other_time_documents)
        assert not a.context or max(day[d] for d in a.context[:5] if d[-1] in "01234") <= a.asked_on


def test_contact_notes_do_not_name_the_thread(planned):
    for d in planned[0]:
        assert bool(d.mentions) == (d.id[-1] not in "56")
        assert d.mentions or d.thread in d.forbidden


@pytest.mark.parametrize(
    "bad",
    [
        fact("room 12 code", "code"),
        fact("team size", "number", "people", 2, 9),
        fact("height", "number", "", 10, 900),
        fact("colour", "choice", options=["red", "dark red", "blue", "green"]),
        fact("colour", "choice", options=["red", "blue"]),
    ],
)
def test_vague_facts_are_refused(bad):
    assert usable_fact(bad) is None


def test_named_options_make_a_choice():
    status = fact("current status", "code", options=["active", "paused", "finished", "planned"])
    assert usable_fact(status) == "choice active|paused|finished|planned"
    assert usable_fact(fact("door code", "code")) == "code"


def test_a_refused_topic_says_why():
    broken = json.loads(json.dumps(RAW))
    broken["projects"][0]["description"] = "the silver tournament of the knight"
    topic, why = check_topic(broken)
    assert topic is None and why.startswith("projects: only 5")


def test_topics_with_unclear_names_are_refused():
    broken = json.loads(json.dumps(RAW))
    broken["projects"][0]["name"] = "Golden Pawn Junior"
    assert usable_topic(broken) is None
    assert usable_topic(RAW | {"changing_facts": RAW["changing_facts"][:1]}) is None


def test_question_checks(planned):
    single = next(a for a in planned[1] if a.type == "single" and a.style == "direct")
    good = f"Which one did we choose for {single.thread}?"
    assert usable_question(single, good)
    assert not usable_question(single, good.replace("?", "."))
    assert not usable_question(single, f"Is it {single.required[0][0]} for {single.thread}?")
    assert not usable_question(single, "Which one did we choose for the event?")
    assert not usable_question(single, f"Which one did the user choose for {single.thread}?")
    nothing = next(a for a in planned[1] if a.type == "unanswerable" and a.style == "direct")
    assert not usable_question(nothing, f"When is {nothing.thread}, and what is the menu?")
    indirect = next(a for a in planned[1] if a.type == "single" and a.style == "indirect")
    assert not usable_question(indirect, f"What is it for {indirect.thread}?")
    assert not usable_question(indirect, f"What {indirect.avoid[0]} did the event have?")


def test_only_confirmed_answers_count(planned):
    updated = next(a for a in planned[1] if a.type == "updated")
    new, old = updated.required[0][0], updated.other_times[0]
    assert confirmed(updated, f"It is {new}.")
    assert not confirmed(updated, f"It was {old}, now {new}.")
    assert not confirmed(updated, MISSING)
    nothing = next(a for a in planned[1] if a.type == "unanswerable")
    assert confirmed(nothing, "NOT FOUND") and not confirmed(nothing, "Pasta.")


class FakeModel:
    """Follows the requests like a good model would, without understanding them."""

    def __init__(self):
        self.rng = random.Random(3)
        self.answers = {}

    def __call__(self, batch, schema, longest):
        return [self.reply(b[-1]["content"], schema) for b in batch]

    def reply(self, text, schema):
        if text.startswith("List "):
            start = re.search(r"start with the letter (\w)", text)
            first = start[1] if start else "K"
            sound = lambda: self.rng.choice("aeiou") + self.rng.choice("bdfgklmnprst")  # noqa: E731
            return json.dumps({"items": [first + sound() + sound() + sound() for _ in range(12)]})
        if text.startswith("Invent "):
            tail = "".join(self.rng.choices("bcdfghjklmnp", k=6))
            topic = json.loads(json.dumps(RAW))
            for t in topic["projects"]:
                t["name"] += f" {tail.title()}"
            return json.dumps(topic)
        if "Write one note" in text:
            lines = re.findall(r"^- (.+) \((.+?)\): (.+)$", text, re.MULTILINE)
            subject = re.search(r'It is about "(.+?)"', text)
            said = "\n".join(f"I noted for {of} that the {what} is {v}." for what, of, v in lines)
            filler = (
                "It was a calm day and everything went as it should, so there is little more to tell. " * 4
            )
            return (
                f"**Notes of the day**\n\n{'About ' + subject[1] + '.' if subject else ''} {said}\n{filler}"
            )
        if text.startswith("Write one question"):
            keep = re.search(r"Keep exactly: (.+?)\. Ask", text)
            named = re.search(r'Use the exact name "(.+?)"', text)
            self.count = getattr(self, "count", 0) + 1
            number = "".join(chr(97 + int(c)) for c in str(self.count))
            about = named[1] if named else "that tournament"
            return f"What did I note about item {number} {keep[1] if keep else ''} for {about}?"
        return MISSING  # confirms only the unanswerable questions


def test_whole_run_with_a_fake_model(tmp_path, monkeypatch):
    config = yaml.safe_load(build.CONFIG.read_text(encoding="utf-8")) | {"libraries": 3, "areas": 5}
    test = TestContent()
    test.add("bench", ["Who runs the harbour?"], ["Nothing in here is shared with the notes at all."])
    monkeypatch.setattr("cortex_ml.data.leakage.load_test_content", lambda: test)
    model = FakeModel()
    build.make_topics(config, model, tmp_path, "0/2")
    build.make_topics(config, model, tmp_path, "1/2")
    build.join_topics(tmp_path)
    build.write_shard(config, model, tmp_path, "0/2", None)
    build.write_shard(config, model, tmp_path, "1/2", None)
    before = (tmp_path / "libraries-0.jsonl").read_text(encoding="utf-8")
    with (tmp_path / "libraries-0.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"library": "n0')  # the session ended in the middle of a line
    build.write_shard(config, model, tmp_path, "0/2", None)  # nothing left to do
    assert (tmp_path / "libraries-0.jsonl").read_text(encoding="utf-8") == before
    build.finish(config, tmp_path, tmp_path / "report.json")
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert (report["libraries"], report["notes"], report["remaining_leaks"]) == (3, 126, 0)
    assert set(report["by_type"]) == {"unanswerable"}
    notes = [json.loads(x) for x in (tmp_path / "notes.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all(n["title"] == "Notes of the day" and "**" not in n["text"] for n in notes)


def test_topics_are_saved_early_and_continued(tmp_path):
    config = yaml.safe_load(build.CONFIG.read_text(encoding="utf-8"))
    config |= {"libraries": 6, "areas": 40, "topics_at_once": 2}
    model, calls = FakeModel(), []

    def stops(batch, schema, longest):
        if batch[0][-1]["content"].startswith("Invent "):
            calls.append(batch)
            if len(calls) == 2:
                raise KeyboardInterrupt
        return model(batch, schema, longest)

    with pytest.raises(KeyboardInterrupt):
        build.make_topics(config, stops, tmp_path, "0/1")
    first = (tmp_path / "topics-0.jsonl").read_text(encoding="utf-8")
    assert len(first.splitlines()) == 2
    build.make_topics(config, model, tmp_path, "0/1")
    build.join_topics(tmp_path)
    assert (tmp_path / "topics-0.jsonl").read_text(encoding="utf-8").startswith(first)
    topics = json.loads((tmp_path / "topics.json").read_text(encoding="utf-8"))["topics"]
    assert len({t["area"] for t in topics}) == len(topics) == 6  # and not all 40


def test_refused_topics_are_tried_three_times_with_the_reason(tmp_path):
    config = yaml.safe_load(build.CONFIG.read_text(encoding="utf-8")) | {"libraries": 1, "areas": 1}
    model, asked = FakeModel(), []

    def cut_off(batch, schema, longest):
        if batch[0][-1]["content"].startswith("Invent "):
            asked.extend(b[-1]["content"] for b in batch)
            return ["{" for _ in batch]
        return model(batch, schema, longest)

    build.make_topics(config, cut_off, tmp_path, "0/1")
    assert ["too long" in text for text in asked] == [False, True, True]


def test_the_second_gpu_does_not_wait_forever(tmp_path):
    with pytest.raises(SystemExit, match="first GPU"):
        build.make_topics({}, FakeModel(), tmp_path, "1/2", patience=0)


def test_notes_about_the_task_are_refused(planned):
    note = planned[0][0]
    assert not note_problems(note, "Monday\n\nWe met in the hall and it went well.")
    assert note_problems(note, "Monday\n\nI kept the exact names as provided.")
    assert note_problems(note, f"Monday\n\n{note.statements[0].text}")


def test_cortexbench_names_are_found_as_names_only():
    pattern = build.bench_name_pattern()
    assert pattern.search("I met Ada in Aldermere") and pattern.search("The plan for Paper Lanterns")
    assert not pattern.search("a quill and some paper lanterns")
