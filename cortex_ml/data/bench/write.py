"""Turns planned documents into text, and checks every text against its plan.

The checks are what makes the benchmark trustworthy. A language model likes to add a price or a date of
its own, and that could quietly give an "unanswerable" question an answer.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from cortex_ml.data.bench.plan import PlannedDocument, Question
from cortex_ml.data.bench.values import MONTHS
from cortex_ml.evaluate.answers import contains, words

Messages = list[dict[str, str]]
# Takes a batch of conversations and returns one reply for each.
Model = Callable[[list[Messages]], list[str]]

_MONTH = "|".join(MONTHS)
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_DATE = re.compile(rf"\b{_DAY}(?: of)? ({_MONTH})\b|\b({_MONTH}) {_DAY}\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d")
# "[Your Name]" and the like, which models leave in letters.
_ASKED = re.compile(r"[^.!?\n]*\?")
_PLACEHOLDER = re.compile(r"\[[A-Za-z][A-Za-z ']*\]")
MIN_WORDS, MAX_WORDS = 60, 320


def split_dates(text: str) -> tuple[set[tuple[int, str]], str]:
    """All day-and-month dates, and the text without them. "23 April" is then not mistaken for 23."""
    found = {(int(m[1] or m[4]), (m[2] or m[3]).lower()) for m in _DATE.finditer(text)}
    return found, _DATE.sub(" ", text)


def remove_placeholders(text: str) -> str:
    """Drops "[Your Name]" and similar gaps. A line that only held a gap disappears."""
    lines = []
    for line in text.split("\n"):
        kept = (
            re.sub(r"\s+([,.!?])", r"\1", _PLACEHOLDER.sub("", line)) if _PLACEHOLDER.search(line) else line
        )
        if kept.strip() or not line.strip():
            lines.append(kept)
    return "\n".join(lines).strip()


def problems(document: PlannedDocument, text: str) -> list[str]:
    """Why a text cannot be used. The messages are also shown to the model when it tries again."""
    out = []
    size = len(text.split())
    if not MIN_WORDS <= size <= MAX_WORDS:
        out.append(f"It has {size} words. Write between 100 and 250 words.")
    # A short last line can be a greeting or a name. A long one without a full stop was cut off.
    last_line = text.rstrip().rsplit("\n", 1)[-1]
    if len(last_line.split()) > 8 and not re.search(r"[.!?)\"'\u201d\u2019]$", last_line):
        out.append("It stops in the middle of a sentence. Write a shorter text and finish it.")
    said = _ASKED.sub(" ", text)
    for statement in document.statements:
        missing = [v.text for v in statement.values if not any(contains(text, s) for s in v.spellings)]
        if missing:
            exact = " and ".join(f'"{m}"' for m in missing)
            out.append(f"It must clearly say: {statement.text} Copy {exact} exactly, with numbers in digits.")
        elif not all(any(contains(said, s) for s in v.spellings) for v in statement.values):
            out.append(f"State this as a fact, do not only ask about it: {statement.text}")
    out += [f'It must contain the exact words "{m}".' for m in document.mentions if not contains(text, m)]

    year, month, day = document.day.split("-")
    allowed_dates, allowed_text = {(int(day), MONTHS[int(month) - 1].lower())}, f"{int(day)} {day} {year}"
    allowed_text += f" {document.day} {document.title} {' '.join(document.mentions)}"
    for statement in document.statements:
        found, rest = split_dates(statement.text)
        allowed_dates |= found
        allowed_text += f" {rest}"
    dates, rest = split_dates(text)
    out += [f'Do not mention the date "{d} {m}".' for d, m in sorted(dates - allowed_dates)]
    known = set(words(allowed_text))
    invented = {w for w in words(rest) if _NUMBER.search(w)} - known
    out += [f'Do not use the number "{n}".' for n in sorted(invented)]

    for value in document.forbidden:
        # Numbers are already covered above. Checking them again would trip over shared digits.
        if not value.replace(",", "").replace(".", "").isdigit() and contains(rest, value):
            out.append(f'Do not mention "{value}".')
    out += [f'Do not leave a gap like "{g}".' for g in _PLACEHOLDER.findall(text)]
    lower = text.lower()
    out += [f'Do not write about "{s}".' for s in document.signals if s in lower]
    return out


SYSTEM = (
    "You write realistic personal documents for a test of a search app. You follow the rules exactly, "
    "because every invented detail would make the test wrong. You answer with the document text only."
)


def document_prompt(document: PlannedDocument, feedback: Sequence[str] = ()) -> Messages:
    facts = "\n".join(f"- {s.text}" for s in document.statements)
    rules = [
        "Include every fact above. Keep all names, numbers, dates and codes exactly as written.",
        "Say the facts in your own words, spread over the text, not as a list of the same sentences.",
        "Do not add any other number, date, price, or name of a person, company or place.",
        "Write numbers from the facts in digits. Write any other small amount as a word.",
        "Fill the rest with believable everyday detail, but no further facts about plans, costs or people.",
        f"Write 100 to 250 words. It was written on {document.day}. Do not add a title.",
    ]
    rules += [f'Use the exact words "{m}" at least once.' for m in document.mentions]
    if document.signals:
        rules.append(f"Never write about: {', '.join(document.signals)}.")
    request = (
        f'The writer is {document.persona}. Write {document.kind}, titled "{document.title}".\n\n'
        f"Facts:\n{facts}\n\nRules:\n" + "\n".join(f"{i}. {r}" for i, r in enumerate(rules, 1))
    )
    if feedback:
        request += "\n\nAn earlier version was rejected:\n" + "\n".join(f"- {f}" for f in feedback)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": request}]


def strip_wrapping(text: str) -> str:
    """Removes a thinking block or a code fence around the whole reply."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if match := re.fullmatch(r"```\w*\n(.*)\n```", text, flags=re.DOTALL):
        text = match[1].strip()
    return text


def write_documents(
    documents: Sequence[PlannedDocument],
    model: Model,
    accept: Callable[[PlannedDocument, str], None],
    attempts: int = 8,
) -> dict[str, list[str]]:
    """Asks for each document until it passes every check. Returns the ones that never did."""
    todo: dict[str, list[str]] = {d.id: [] for d in documents}
    by_id = {d.id: d for d in documents}
    for attempt in range(1, attempts + 1):
        if not todo:
            break
        waiting = [by_id[i] for i in todo]
        replies = model([document_prompt(d, todo[d.id]) for d in waiting])
        for document, reply in zip(waiting, replies, strict=True):
            text = strip_wrapping(reply)
            if found := problems(document, text):
                todo[document.id] = found
                if attempt == attempts:
                    print(f"--- rejected {document.id}: {found}\n{text}\n", flush=True)
            else:
                accept(document, text)
                del todo[document.id]
        print(f"attempt {attempt}: {len(waiting) - len(todo)} accepted, {len(todo)} left", flush=True)
    return todo


def question_prompt(question: Question) -> Messages:
    return [
        {
            "role": "user",
            "content": "Rewrite this question the way a person would quickly ask their notes app. "
            "Keep the meaning, all names, numbers, dates and months. Use other words where it stays natural. "
            f"Answer with the question only.\n\n{question.text}",
        }
    ]


def usable_rewrite(question: Question, topic_names: Sequence[str], rewrite: str) -> bool:
    """A rewrite has to keep what identifies the question, and must not give away the answer."""
    if "\n" in rewrite or not rewrite.endswith("?") or not 3 <= len(rewrite.split()) <= 30:
        return False
    asks, asked = rewrite.lower(), question.text.lower()
    # "How many help?" must not become "Who helps?", and "in June, what was the date?" not "When is it?".
    if asks.startswith("who") and not asked.startswith(("who", "which photographer")):
        return False
    if asks.startswith("when") and not re.match(r"when|on which date|what is the (?!.*time)", asked):
        return False
    numbers = {w for w in words(rewrite) if _NUMBER.search(w)}
    if not numbers <= set(words(question.text)):
        return False
    names_and_numbers = re.findall(r"\b(?:\d[\w.,:-]*|[A-Z][\w-]+)", question.text)
    fixed = [w for w in names_and_numbers if w in MONTHS or w[0].isdigit()]
    if not all(contains(rewrite, w) for w in fixed):
        return False
    if not any(contains(rewrite, name) for name in topic_names):
        return False
    return not any(contains(rewrite, s) for spellings in question.required for s in spellings)


FILLER = (
    "I wrote this down quickly before dinner, so it is not very tidy. Everything else is going as it should, "
    "and I will add more when there is more to say. The weather was grey all day and the kettle was on "
    "most of the afternoon. It helps to have these things in one place, because I always forget which "
    "notebook I used. Nothing here is urgent, but I would rather not have to look for it again later."
)


def plain_model(documents: Sequence[PlannedDocument]) -> Model:
    """Writes documents without a language model, for tests and dry runs. Too uniform for real results."""
    by_prompt = {document_prompt(d)[1]["content"]: d for d in documents}

    def reply(conversation: Messages) -> str:
        document = by_prompt[conversation[-1]["content"]]
        facts = [s.text for s in document.statements]
        about = f"This is about {' - '.join(document.mentions)}." if document.mentions else ""
        return "\n\n".join([f"{about} {FILLER}".strip(), *facts])

    return lambda batch: [reply(c) for c in batch]
