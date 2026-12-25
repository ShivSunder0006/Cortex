"""Invented values for facts: amounts, dates, names. Each knows every spelling that counts as correct."""

from __future__ import annotations

import random
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]  # fmt: skip


@dataclass(frozen=True)
class Value:
    text: str
    spellings: tuple[str, ...]


@dataclass(frozen=True)
class Names:
    first_names: list[str]
    last_names: list[str]
    company_words: list[str]
    company_kinds: list[str]
    towns: list[str]


def spell_date(day: date) -> Value:
    month, n = MONTHS[day.month - 1], day.day
    suffix = "th" if 11 <= n <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    numbered = f"{n}{suffix}"
    forms = [
        f"{n} {month}",
        f"{month} {n}",
        f"{numbered} {month}",
        f"{numbered} of {month}",
        f"{month} {numbered}",
    ]
    return Value(f"{n} {month} {day.year}", (*forms, day.isoformat()))


class ValueMaker:
    """Never gives the same number, name or code twice in a library. Choices from a list can repeat
    between threads, but `avoid` keeps them different within one thread.
    """

    def __init__(self, rng: random.Random, names: Names):
        self.rng = rng
        self.names = names
        self.used: set[str] = set()

    def _unique(self, make) -> str:
        for _ in range(2000):
            candidate = make()
            if candidate.lower() not in self.used:
                self.used.add(candidate.lower())
                return candidate
        raise RuntimeError("ran out of unused values")

    def _number(self, low: int, high: int, step: int = 1) -> str:
        # Years are left out, because documents mention them anyway.
        def make() -> str:
            n = self.rng.randrange(low, high + 1, step)
            return "2025" if 2020 <= n <= 2030 else str(n)

        self.used.add("2025")
        return f"{int(self._unique(make)):,}"

    def person(self) -> Value:
        first = self._unique(lambda: self.rng.choice(self.names.first_names))
        last = self._unique(lambda: self.rng.choice(self.names.last_names))
        return Value(f"{first} {last}", (f"{first} {last}", last, first))

    def company(self) -> Value:
        word = self._unique(lambda: self.rng.choice(self.names.company_words))
        return Value(f"{word} {self.rng.choice(self.names.company_kinds)}", (word,))

    def town(self) -> Value:
        name = self._unique(lambda: self.rng.choice(self.names.towns))
        return Value(name, (name,))

    def code(self) -> Value:
        letters = "ABCDEFGHJKLMNPRSTUVWXYZ"
        code = self._unique(
            lambda: f"{self.rng.choice(letters)}{self.rng.choice(letters)}-{self.rng.randrange(1000, 9999)}"
        )
        return Value(code, (code,))

    def clock(self) -> Value:
        time = self._unique(lambda: f"{self.rng.randrange(5, 21):02d}:{self.rng.randrange(1, 59):02d}")
        return Value(time, (time, time.lstrip("0")))

    def day_after(self, start: date) -> Value:
        """A future date that a plan could mention."""
        while True:
            day = start + timedelta(days=self.rng.randrange(200, 420))
            if day.isoformat() not in self.used:
                self.used.add(day.isoformat())
                return spell_date(day)

    def make(self, kind: str, stated_on: date, avoid: Collection[str] = ()) -> Value:
        """`kind` is the `value` field of a topic file, for example `money 850 14500 50`."""
        name, _, rest = kind.partition(" ")
        if name == "choice":
            text = self.rng.choice([c for c in rest.split("|") if c not in avoid])
            return Value(text, (text,))
        if name == "weekday":
            text = self.rng.choice([d for d in WEEKDAYS if d not in avoid])
            return Value(text, (text, text + "s"))
        if name in ("number", "plain"):
            low, high, unit = rest.split(" ", 2)
            n = self._number(int(low), int(high))
            if name == "number":
                return Value(f"{n} {unit}", (n,))
            plain = n.replace(",", "")
            return Value(plain, tuple(dict.fromkeys((plain, n))))
        if name == "money":
            low, high, step = map(int, rest.split())
            n = self._number(low, high, step)
            return Value(f"{n} euros", (n,))
        if name == "decimal":
            low, high, unit = rest.split(" ", 2)
            n = self._unique(lambda: f"{self.rng.randrange(int(low), int(high))}.{self.rng.randrange(1, 10)}")
            return Value(f"{n} {unit}", (n,))
        if name == "version":
            v = self._unique(
                lambda: f"{self.rng.randrange(1, 9)}.{self.rng.randrange(1, 40)}.{self.rng.randrange(1, 20)}"
            )
            return Value(v, (v, f"v{v}"))
        simple = {"code": self.code, "time": self.clock}
        return self.day_after(stated_on) if name == "date" else simple[name]()
