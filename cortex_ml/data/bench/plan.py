"""Decides everything about a library before any text is written: facts, dates, documents, questions.

Each thread (a project, trip, survey...) gets eight documents:

    0 kickoff    fixed 1 and 2, changing A (first value), the person
    1 meeting    fixed 3, changing B (first value), the company
    2 update     changing A (second value), fixed 4
    3 article    disputed (first source)
    4 message    disputed (second source), changing B (second value)
    5 follow-up  fixed 5, and in every second thread changing A (third value)
    6 person     two facts about the person. Does not name the thread
    7 company    two facts about the company. Does not name the thread
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from cortex_ml.data.bench.values import MONTHS, Names, Value, ValueMaker, spell_date

KINDS = {
    0: "a first note after starting",
    1: "meeting notes",
    2: "a short update email to yourself",
    3: "notes you took while reading a specialist article",
    4: "a chat message or letter you received, copied into your notes",
    5: "a follow-up note",
    6: "a contact note about a person",
    7: "a contact note about a company",
}


@dataclass(frozen=True)
class Statement:
    """One thing a document must say. `values` must all appear in the text."""

    text: str
    values: tuple[Value, ...]


@dataclass
class PlannedDocument:
    id: str
    library: str
    thread: str
    kind: str
    title: str
    day: str
    persona: str
    statements: list[Statement]
    # Phrases the text has to contain so that people can find it: the thread name, sometimes its description.
    mentions: list[str]
    forbidden: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Question:
    id: str
    library: str
    thread: str
    type: str
    text: str
    asked_on: str
    required: list[list[str]]
    other_times: list[str]
    documents: list[str]
    # Documents that state a value from another time. They are the interesting mistakes.
    other_time_documents: list[str]


def _month(day: date) -> str:
    return f"{MONTHS[day.month - 1]} {day.year}"


def _month_between(first: date, second: date) -> str:
    """A whole month after `first` and before `second`."""
    year, month = divmod(first.year * 12 + first.month, 12)
    middle = date(year, month + 1, 15)
    if (middle.year, middle.month) >= (second.year, second.month):
        raise ValueError("the two dates are too close")
    return _month(middle)


def plan_library(
    name: str, topic: dict, names: Names, seed: int
) -> tuple[list[PlannedDocument], list[Question]]:
    rng = random.Random(f"{seed}:{name}")
    make = ValueMaker(rng, names)
    documents: list[PlannedDocument] = []
    questions: list[Question] = []
    for number, (thread, description) in enumerate(topic["threads"]):
        docs, asked = _plan_thread(name, topic, number, thread, description, rng, make)
        documents += docs
        questions += asked
    documents.sort(key=lambda d: (d.day, d.id))
    return documents, questions


def _plan_thread(library, topic, number, thread, description, rng, make):
    start = date(2025, 1, 10) + timedelta(days=rng.randrange(0, 150))
    gaps = [0, rng.randrange(8, 20), rng.randrange(75, 100), rng.randrange(8, 25), rng.randrange(10, 25)]
    gaps += [rng.randrange(80, 110), rng.randrange(3, 30), rng.randrange(3, 30)]
    days, day = [], start
    for gap in gaps:
        day += timedelta(days=gap)
        days.append(day)
    # Contact notes are written soon after the person or company first appears.
    days[6] = days[0] + timedelta(days=rng.randrange(1, 60))
    days[7] = days[1] + timedelta(days=rng.randrange(1, 60))
    asked_on = date(2026, 6, 1) + timedelta(days=rng.randrange(0, 60))
    ids = [f"{library}-{number}{slot}" for slot in range(8)]
    fixed = rng.sample(topic["fixed"], 5)
    first, second = rng.sample(topic["changing"], 2)
    disputed = rng.choice(topic["disputed"])
    missing = rng.sample(topic["missing"], 2)
    statements: dict[int, list[Statement]] = {slot: [] for slot in range(8)}
    questions: list[Question] = []

    def fill(template: str, **values: str) -> str:
        text = template.format(t=thread, **values)
        return text[0].upper() + text[1:]

    def ask(kind, text, required, sources, other_times=(), old_sources=(), by_description=False):
        if by_description:
            text = text.replace(thread, description)
        text = text[0].upper() + text[1:]
        name = f"{library}-{number}-q{len(questions):02d}"
        questions.append(
            Question(
                name, library, thread, kind, text, asked_on.isoformat(),
                [list(v.spellings) for v in required], [s for v in other_times for s in v.spellings],
                [ids[s] for s in sources], [ids[s] for s in old_sources],
            )
        )  # fmt: skip

    # Fixed facts, one question each. Documents 0 and 5 also contain the description of the thread.
    for fact, slot in zip(fixed, (0, 0, 1, 2, 5), strict=True):
        value = make.make(fact["value"], days[slot])
        statements[slot].append(Statement(fill(fact["say"], v=value.text), (value,)))
        described = slot in (0, 5) and rng.random() < 0.5
        ask("single", rng.choice(fact["ask"]).format(t=thread), [value], [slot], by_description=described)

    # Changing facts: the value now, the value at an earlier time, and when it changed.
    for fact, slots in ((first, (0, 2, 5) if number % 2 else (0, 2)), (second, (1, 4))):
        values: list[Value] = []
        for s in slots:
            values.append(make.make(fact["value"], days[s], avoid=[v.text for v in values]))
        if fact["value"] == "version":
            values.sort(key=lambda v: [int(part) for part in v.text.split(".")])
        for value, slot in zip(values, slots, strict=True):
            statements[slot].append(Statement(fill(fact["say"], v=value.text), (value,)))
        now = rng.choice(fact["ask_now"]).format(t=thread)
        ask("updated", now, values[-1:], slots[-1:], values[:-1], slots[:-1])
        if fact is first:
            then = f"In {_month_between(days[slots[0]], days[slots[1]])}, {fact['ask_then'].format(t=thread)}"
            ask("temporal", then, values[:1], slots[:1], values[1:], slots[1:])
        else:
            when = fact["ask_when"].format(t=thread, v=values[1].text)
            ask("temporal", when, [spell_date(days[slots[1]])], slots[1:2])

    # Two sources that disagree. Neither replaces the other, so a good answer gives both.
    sources = [make.make(disputed["value"], days[s]) for s in (3, 4)]
    for value, slot in zip(sources, (3, 4), strict=True):
        statements[slot].append(Statement(fill(disputed["say"], v=value.text), (value,)))
    ask("contradiction", disputed["ask"][0].format(t=thread), sources, (3, 4))

    # A person and a company with their own documents, for questions that need two documents.
    person, company = make.person(), make.company()
    roles = topic["roles"]
    statements[0].append(Statement(fill(roles["person"]["say"], e=person.text), (person,)))
    statements[1].append(Statement(fill(roles["company"]["say"], e=company.text), (company,)))
    town, extension = make.town(), make.make("plain 300 990 x", days[6])
    office, contact = make.town(), make.person()
    who, firm = person.text, company.text
    statements[6] = [
        Statement(f"{who} lives in {town.text}.", (person, town)),
        Statement(f"The phone extension of {who} is {extension.text}.", (person, extension)),
    ]
    statements[7] = [
        Statement(f"{firm} has its office in {office.text}.", (company, office)),
        Statement(f"Our contact at {firm} is {contact.text}.", (company, contact)),
    ]
    to_person, to_firm = roles["person"]["refer"], roles["company"]["refer"]
    ask("multi", f"In which town does {to_person} live?".format(t=thread), [town], (0, 6))
    ask("multi", f"What is the phone extension of {to_person}?".format(t=thread), [extension], (0, 6))
    if rng.random() < 0.5:
        ask("multi", f"Where is the office of {to_firm}?".format(t=thread), [office], (1, 7))
    else:
        ask("multi", f"Who is our contact at {to_firm}?".format(t=thread), [contact], (1, 7))

    for item in missing:
        ask("unanswerable", rng.choice(item["ask"]).format(t=thread), [], ())

    titles = {
        0: f"Starting {thread}", 1: f"Meeting about {thread}", 2: f"Update on {thread}",
        3: f"Reading for {thread}", 4: f"Message about {thread}", 5: f"Where we are with {thread}",
        6: f"Contact: {who}", 7: f"Contact: {firm}",
    }  # fmt: skip
    every_value = {v.text: v for group in statements.values() for s in group for v in s.values}
    documents = []
    for slot in range(8):
        own = {v.text for s in statements[slot] for v in s.values}
        others = [s for text, v in every_value.items() if text not in own for s in v.spellings]
        about_thread = slot < 6
        documents.append(
            PlannedDocument(
                ids[slot], library, thread, KINDS[slot], titles[slot], days[slot].isoformat(),
                topic["persona"], statements[slot],
                ([thread] + ([description] if slot in (0, 5) else [])) if about_thread else [],
                # A contact note that names the thread would turn a two-document question into an easy one.
                others + ([] if about_thread else [thread]),
                [s for item in topic["missing"] for s in item["signals"]] if about_thread else [],
            )
        )  # fmt: skip
    return documents, questions
