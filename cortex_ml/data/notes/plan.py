"""Plans synthetic personal notes for training: which facts are true when, in which note, and what is asked.

The method is that of CortexBench, but nothing is shared with it. Topics, names, titles and questions come
from the open model that writes the notes, so no wording of ours or of another model gets into the data.

Each thread gets seven notes:

    0  fixed 1, changing A (first value), the person      4  changing A (third value), fixed 5
    1  fixed 2, changing B (first value), the company     5  the person's details. Does not name the thread
    2  changing A (second value), fixed 3                 6  the company's details. Does not name the thread
    3  fixed 4, changing B (second value)
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from cortex_ml.data.bench.plan import PlannedDocument, Statement
from cortex_ml.data.bench.values import MONTHS, Names, Value, ValueMaker, spell_date
from cortex_ml.evaluate.answers import contains, words

KINDS = ["number", "money", "date", "time", "weekday", "code", "choice"]
THREADS = 6

# The patterns keep a name a name and a detail a short label, whatever the model had in mind.
_TEXT = {"type": "string", "minLength": 3, "maxLength": 90}
_NAME = {"type": "string", "pattern": "^[A-Z][a-z]{2,11}( [A-Z][a-z]{2,11}){1,3}$"}
_LABEL = {"type": "string", "pattern": "^[a-z]{2,14}( [a-z]{2,14}){1,5}$"}


def _list(item: dict, low: int, high: int) -> dict:
    return {"type": "array", "items": item, "minItems": low, "maxItems": high}


def _object(**fields: dict) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


FACT = _object(
    detail=_LABEL, kind={"enum": KINDS}, unit={"type": "string", "maxLength": 30},
    low={"type": "integer", "minimum": 0, "maximum": 900000},
    high={"type": "integer", "minimum": 0, "maximum": 900000},
    options=_list({"type": "string", "maxLength": 40}, 0, 8),
)  # fmt: skip
TOPIC = _object(
    persona=_TEXT, projects=_list(_object(name=_NAME, description=_TEXT), THREADS, THREADS + 2),
    fixed_facts=_list(FACT, 7, 10), changing_facts=_list(FACT, 4, 6),
    person_role=_LABEL, person_facts=_list(FACT, 3, 5), company_role=_LABEL, company_facts=_list(FACT, 3, 5),
    never_recorded=_list(_LABEL, 3, 4),
)  # fmt: skip


@dataclass(frozen=True)
class Ask:
    """A question to be written: what it is about, and what the right answer holds."""

    id: str
    library: str
    thread: str
    type: str
    about: str  # what is asked, for the writer
    style: str  # "direct" names the thread, "indirect" describes it in other words
    avoid: list[str]  # words an indirect question must not use
    must_have: list[str]
    asked_on: str
    required: list[list[str]]
    other_times: list[str]
    documents: list[str]
    other_time_documents: list[str]
    context: list[str] = field(default_factory=list)  # notes shown when the question is checked


def usable_fact(fact: dict) -> str | None:
    """The value recipe for `ValueMaker.make`, or None if the model's idea cannot be used."""
    kind, unit = fact["kind"], fact["unit"].strip().lower()
    low, high = fact["low"], fact["high"]
    if not 1 <= len(fact["detail"].split()) <= 10 or re.search(r"\d", fact["detail"]):
        return None
    named = [o for o in fact["options"] if words(o) and not re.search(r"\d", o)]
    if kind == "choice" or (kind in ("date", "time", "code") and len(set(named)) >= 4):
        # A model may call "active, paused, ..." a code. The options say what it meant.
        options = list(dict.fromkeys(o.strip() for o in fact["options"] if o.strip()))
        clear = all(not contains(a, b) for a in options for b in options if a != b and words(b))
        plain = all(words(o) and "|" not in o and not re.search(r"\d", o) for o in options)
        return f"choice {'|'.join(options)}" if len(options) >= 4 and plain and clear else None
    if kind in ("number", "money"):
        low, high = max(low, 11), max(high, 0)
        # A narrow range runs out of different values, and small numbers appear in any text.
        if high - low < 80:
            return None
        if kind == "money":
            step = 1 if high < 500 else 5 if high < 5000 else 50
            return f"money {low // step * step} {high} {step}" if (high - low) // step >= 80 else None
        return f"number {low} {high} {unit}" if re.fullmatch(r"[a-z][a-z ]{1,28}", unit) else None
    return kind


def check_topic(topic: dict) -> tuple[dict | None, str]:
    """The topic with value recipes instead of ideas. Or None, and what the model should do better."""

    def facts(name: str, needed: int) -> list[dict]:
        found: dict[str, dict] = {}
        for f in topic[name]:
            if recipe := usable_fact(f):
                found.setdefault(
                    f["detail"].strip().lower(), {"detail": f["detail"].strip(), "value": recipe}
                )
        if len(found) < needed:
            wrong.append(f"{name}: only {len(found)} of {len(topic[name])} had a clear label and value")
        return list(found.values())

    wrong: list[str] = []
    threads = {}
    for t in topic["projects"]:
        name, description = t["name"].strip(" ."), t["description"].strip(" .")
        overlap = set(words(name)) & set(words(description))
        fits = 2 <= len(name.split()) <= 5 and len(description.split()) >= 3
        # One shared word is fine. A description that repeats the name would give the name away.
        if fits and len(overlap) <= 1 and not re.search(r"\d|_", name + description):
            threads.setdefault(name.lower(), [name, description])
    # One name inside another would make questions unclear.
    names = [n for n, _ in threads.values()]
    if len(threads) < THREADS:
        wrong.append(f"projects: only {len(threads)} names had 2 to 5 words and a description in other words")
    elif any(contains(a, b) for a in names for b in names if a != b):
        wrong.append("projects: one name is part of another")
    out = {
        "persona": topic["persona"], "threads": list(threads.values())[:THREADS],
        "fixed": facts("fixed_facts", 5), "changing": facts("changing_facts", 2),
        "person": facts("person_facts", 2), "company": facts("company_facts", 2),
        "person_role": topic["person_role"].strip(" ."), "company_role": topic["company_role"].strip(" ."),
        "missing": list(dict.fromkeys(m.strip(" .") for m in topic["never_recorded"])),
    }  # fmt: skip
    if len(out["missing"]) < 3:
        wrong.append("never_recorded: fewer than 3 different details")
    return (None, "; ".join(wrong)) if wrong else (out, "")


def usable_topic(topic: dict) -> dict | None:
    return check_topic(topic)[0]


def _month_between(first: date, second: date) -> str:
    month = first.year * 12 + first.month  # the month after `first`
    if month >= second.year * 12 + second.month - 1:
        raise ValueError("the two dates are too close")
    return f"{MONTHS[month % 12]} {month // 12}"


def plan_library(name: str, topic: dict, names: Names, seed: int) -> tuple[list[PlannedDocument], list[Ask]]:
    rng = random.Random(f"{seed}:{name}")
    make = ValueMaker(rng, names)
    documents, asks = [], []
    for number, (thread, description) in enumerate(topic["threads"]):
        docs, asked = _plan_thread(name, topic, number, thread, description, rng, make)
        documents += docs
        asks += asked
    return documents, asks


def _plan_thread(library, topic, number, thread, description, rng, make):
    days = [date(2024, 1, 5) + timedelta(days=rng.randrange(0, 420))]
    for low, high in ((4, 25), (70, 110), (5, 30), (75, 120)):
        days.append(days[-1] + timedelta(days=rng.randrange(low, high)))
    days += [days[0] + timedelta(days=rng.randrange(0, 90)), days[1] + timedelta(days=rng.randrange(0, 90))]
    asked_on = (days[4] + timedelta(days=rng.randrange(5, 120))).isoformat()
    ids = [f"{library}-{number}{slot}" for slot in range(7)]
    statements: dict[int, list[Statement]] = {slot: [] for slot in range(7)}
    asks: list[Ask] = []

    def ask(kind, about, required, slots, *, other=(), other_slots=(), detail="", must_have=(), context=()):
        # Every second question describes things in other words. Keyword search cannot answer those.
        style = "direct" if len(asks) % 2 == number % 2 else "indirect"
        asks.append(
            Ask(
                f"{library}-{number}-q{len(asks):02d}", library, thread, kind, about, style,
                [detail] if detail else [], list(must_have), asked_on,
                [list(v.spellings) for v in required], [s for v in other for s in v.spellings],
                [ids[s] for s in slots], [ids[s] for s in other_slots],
                [ids[s] for s in sorted({*slots, *other_slots, *context})],
            )
        )  # fmt: skip

    def state(slot: int, detail: str, of: Value | str, value: Value) -> None:
        subject = of.text if isinstance(of, Value) else of
        about = (value,) if isinstance(of, str) else (of, value)
        statements[slot].append(Statement(f"{detail} ({subject}): {value.text}", about))

    fixed = rng.sample(topic["fixed"], 5)
    values = []
    for fact, slot in zip(fixed, (0, 1, 2, 3, 4), strict=True):
        values.append(make.make(fact["value"], days[slot]))
        state(slot, fact["detail"], thread, values[-1])
    for i in rng.sample(range(5), 3):
        extra = [(i + 1) % 5]
        ask("single", fixed[i]["detail"], [values[i]], [i], detail=fixed[i]["detail"], context=extra)
    for i, j in ((0, 2), (1, 4), (2, 3)):
        both = f"both the {fixed[i]['detail']} and the {fixed[j]['detail']}"
        ask("multi", both, [values[i], values[j]], [i, j])

    first, second = rng.sample(topic["changing"], 2)
    for fact, slots in ((first, (0, 2, 4)), (second, (1, 3))):
        detail, then = fact["detail"], []
        for slot in slots:
            then.append(make.make(fact["value"], days[slot], avoid=[v.text for v in then]))
            state(slot, detail, thread, then[-1])
        for _ in range(2):
            ask("updated", f"{detail}, as it is now", then[-1:], slots[-1:],
                other=then[:-1], other_slots=slots[:-1], detail=detail)  # fmt: skip
        if fact is first:
            for k in (0, 1):
                month = _month_between(days[slots[k]], days[slots[k + 1]])
                ask("temporal", f"{detail}, as it was in {month}", [then[k]], [slots[k]],
                    other=[v for v in then if v is not then[k]],
                    other_slots=[s for s in slots if s != slots[k]], detail=detail,
                    must_have=month.split())  # fmt: skip
        else:
            ask("temporal", f"the date of the note that says the {detail} is now {then[1].text}",
                [spell_date(days[slots[1]])], [slots[1]], other_slots=[slots[0]], detail=detail,
                must_have=[then[1].spellings[0]])  # fmt: skip

    person, company = make.person(), make.company()
    for who, role, facts, own, home in (
        (person, topic["person_role"], topic["person"], 5, 0),
        (company, topic["company_role"], topic["company"], 6, 1),
    ):
        state(home, role, thread, who)
        for fact in rng.sample(facts, 2):
            value = make.make(fact["value"], days[own])
            state(own, fact["detail"], who, value)
            about = f"the {fact['detail']} of the {role}"
            ask("multi", about, [value], [home, own])
            asks[-1].avoid.append(who.text)

    for item in rng.sample(topic["missing"], 3):
        ask("unanswerable", item, [], [], context=range(5))

    everything = {v.text: v for group in statements.values() for s in group for v in s.values}
    documents = []
    for slot in range(7):
        own = {v.text for s in statements[slot] for v in s.values}
        others = [s for text, v in everything.items() if text not in own for s in v.spellings]
        about_thread = slot < 5
        documents.append(
            PlannedDocument(
                ids[slot], library, thread, description if about_thread else "", "",
                days[slot].isoformat(), topic["persona"], statements[slot],
                [thread] if about_thread else [], others + ([] if about_thread else [thread]),
            )
        )  # fmt: skip
    return documents, asks
