"""The requests to the writing model, and the checks on what comes back.

A question is only kept if the model, shown nothing but the notes, finds the planned answer again. An
unanswerable question is only kept if the model does not find one.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from cortex_ml.data.bench.plan import PlannedDocument
from cortex_ml.data.bench.write import Messages
from cortex_ml.data.notes.plan import Ask
from cortex_ml.evaluate.answers import contains, words

# Takes conversations, a JSON schema or None, and the longest reply in tokens.
Writer = Callable[[list[Messages], dict | None, int], list[str]]

MISSING = "NOT FOUND"
_NUMBER = re.compile(r"\d")
# Signs that the model writes about its task instead of about the person's day.
_ABOUT_THE_TASK = re.compile(
    r"\bas (?:provided|given|listed|instructed|requested)\b|\bexact (?:names?|values?|numbers?)\b"
    r"|\b(?:these|the|all) (?:necessary |required |provided |given )?(?:facts|rules|instructions)\b",
    re.IGNORECASE,
)

_ABOUT_ASKING = re.compile(
    r"\b(?:the user|search box|notes? app|whose name|(?:not|un)known|forgotten|the question)\b", re.IGNORECASE
)


def _user(text: str) -> Messages:
    return [{"role": "user", "content": text}]


def strings(low: int, high: int) -> dict:
    text = {"type": "string", "maxLength": 60}
    items = {"type": "array", "items": text, "minItems": low, "maxItems": high}
    fields = {"properties": {"items": items}, "required": ["items"]}
    return {"type": "object", **fields, "additionalProperties": False}


def list_prompt(what: str, count: int, start: str = "") -> Messages:
    beginning = f" All of them start with the letter {start}." if start else ""
    return _user(
        f"List {count} different {what}.{beginning} No numbering, no explanations, no repeats. "
        'Reply as JSON: {"items": [...]}'
    )


def topic_prompt(area: str, feedback: str = "") -> Messages:
    again = f"\n\nAn earlier attempt was rejected. {feedback}." if feedback else ""
    return _user(
        f"Invent the private notes app of one person. Area of life: {area}.\n\n"
        "Reply as JSON with these fields:\n"
        "- persona: who the person is, in a few words, without a name.\n"
        "- projects: 7 separate projects of the same kind that this person is busy with. A project is one "
        "concrete event, object, case, group or place, not a list, a schedule or a kind of note. Each has an "
        "invented proper name of 2 to 4 words, and a description of 4 to 10 words that says what it is and "
        "shares no word with the name.\n"
        "- fixed_facts: 9 details that every project has once and that never change.\n"
        "- changing_facts: 5 details that every project has and that get a new value every few months.\n"
        "- person_role: what one outside person does for a project, as a job title.\n"
        "- person_facts: 4 details about that person that one may have to look up.\n"
        "- company_role: what one company supplies or does for a project.\n"
        "- company_facts: 4 details about that company.\n"
        "- never_recorded: 4 details one might ask about a project, but that no list above has.\n\n"
        "A detail is like the label of an empty box on a form: 2 to 6 words, without the value. Give the "
        "kind of value that belongs in the box: number, money, date, time, weekday, code or choice. Use at "
        "least 5 of these kinds. For number and money, low and high are the smallest and largest realistic "
        "value, and high is at least 100 more than low, so take large amounts and not small counts. For "
        "number the unit is a plural noun. For choice, give at least 5 clearly "
        "different options of 1 to 3 words. Otherwise leave unit and options empty and set low and high to 0."
        + again
    )


def note_prompt(document: PlannedDocument, feedback: Sequence[str] = ()) -> Messages:
    facts = "\n".join(f"- {s.text}" for s in document.statements)
    # `kind` holds the description of the thread, or nothing in a note about a person or company.
    subject = f'"{document.mentions[0]}", which is {document.kind}' if document.mentions else "a contact"
    rules = [
        "The first line is a short title of your own. Then an empty line, then the note.",
        "Include every fact. Keep names, numbers, dates and codes exactly as given, in digits.",
        "Turn the facts into natural sentences of your own. Never copy the form with the colon.",
        "Add no other number, date, price, or name of a person, company or place.",
        "Write other small amounts as words. Fill up with everyday detail, not with further facts.",
        f"Write 90 to 220 words. It was written on {document.day}.",
    ]
    if document.mentions:
        rules.append(f'Use the exact name "{document.mentions[0]}", and let the reader see what it is.')
    request = (
        f"You are {document.persona}. Write one note for your own notes app. It is about {subject}. Choose a "
        "form that fits: a diary entry, minutes, a message you received, a reminder, or a summary.\n\n"
        f"Facts:\n{facts}\n\nRules:\n" + "\n".join(f"{i}. {r}" for i, r in enumerate(rules, 1))
        + "\n\nAnswer with the note only."
    )  # fmt: skip
    if feedback:
        request += "\n\nAn earlier version was rejected:\n" + "\n".join(f"- {f}" for f in feedback)
    return _user(request)


def split_title(text: str) -> tuple[str, str]:
    """The first line is the title. Models like to decorate it."""
    title, _, body = text.partition("\n")
    return re.sub(r"^(?:#+|\*+|title:)\s*|\**$", "", title.strip(), flags=re.IGNORECASE).strip(), body.strip()


def note_problems(document: PlannedDocument, text: str) -> list[str]:
    title, body = split_title(text)
    out = []
    if not 1 <= len(title.split()) <= 12 or not body:
        out.append("The first line must be a short title, followed by an empty line and the note.")
    for s in document.statements:
        if s.text.lower() in text.lower():
            out.append(f"Do not copy this form, write a sentence: {s.text}")
    if found := _ABOUT_THE_TASK.search(text):
        out.append(f'Write only what the person would write. Leave out "{found[0]}".')
    return out


def question_prompt(ask: Ask, description: str) -> Messages:
    if ask.style == "direct":
        subject = f'"{ask.thread}"'
        rule = f'Use the exact name "{ask.thread}".'
    else:
        subject = description
        rule = f'Do not use the name "{ask.thread}". Describe it instead.'
        if ask.avoid:
            avoided = ", ".join(f'"{a}"' for a in ask.avoid)
            rule += f" Use other words than these, with the same meaning: {avoided}."
    keep = f" Keep exactly: {' '.join(ask.must_have)}." if ask.must_have else ""
    return _user(
        "Write one question that a person asks about their own work or hobby.\n"
        f"It is about: {subject}\nThe question asks for: {ask.about}\n\n"
        f"{rule}{keep} Ask for exactly this and nothing else, naturally, in at most 25 words. Do not "
        "give or guess the answer, and do not say that something is unknown. Reply with the question only."
    )


def usable_question(ask: Ask, text: str) -> bool:
    if "\n" in text or not text.endswith("?") or not 4 <= len(text.split()) <= 32:
        return False
    if contains(text, ask.thread) != (ask.style == "direct"):
        return False
    if any(contains(text, s) for spellings in ask.required for s in spellings):
        return False
    if _ABOUT_ASKING.search(text) or (ask.type == "unanswerable" and " and what" in text.lower()):
        return False
    if any(contains(text, a) for a in ask.avoid if ask.style == "indirect" or ask.type == "multi"):
        return False
    if not all(contains(text, w) for w in ask.must_have):
        return False
    allowed = set(words(" ".join([*ask.must_have, ask.thread, ask.about])))
    return not {w for w in words(text) if _NUMBER.search(w)} - allowed


def check_prompt(ask: Ask, question: str, notes: Sequence[dict]) -> Messages:
    shown = "\n\n".join(f"{n['title']} (written on {n['day']})\n{n['text']}" for n in notes)
    return _user(
        f"{shown}\n\nToday is {ask.asked_on}. Answer the question in one short sentence, using only the "
        "notes above. Newer notes replace older ones, unless the question is about an earlier time. If the "
        f"notes do not contain the answer, reply only: {MISSING}\n\nQuestion: {question}"
    )


def confirmed(ask: Ask, reply: str) -> bool:
    missing = contains(reply, MISSING)
    if not ask.required:
        return missing
    right = all(any(contains(reply, s) for s in spellings) for spellings in ask.required)
    return right and not missing and not any(contains(reply, s) for s in ask.other_times)
