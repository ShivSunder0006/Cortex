"""Keyword search with SQLite FTS5, the same engine, tokenizer and query rules as the app."""

from __future__ import annotations

import sqlite3
import unicodedata
from collections.abc import Hashable, Sequence

MAX_WORDS = 32
# Keeps vowel signs (Mn, Mc) inside words. Without them, 77% of the hits for single Hindi words did not
# contain the word. The two separators are invisible marks after emoji. The same line is in Migrations.kt.
TOKENIZER = "porter unicode61 categories 'L* N* Co Mn Mc' separators '\ufe0e\ufe0f'"


def fts_query(text: str) -> str | None:
    """Port of FtsQuery.kt: each word becomes a quoted string, joined with OR."""
    letters = [c if c == "_" or unicodedata.category(c)[0] in "LMN" else " " for c in text]
    words = list(dict.fromkeys("".join(letters).lower().split()))[:MAX_WORDS]
    return " OR ".join(f'"{w}"' for w in words) or None


class KeywordIndex[T: Hashable]:
    def __init__(self, ids: Sequence[T], texts: Sequence[str]):
        self.ids = list(ids)
        self.db = sqlite3.connect(":memory:")
        self.db.execute(f'CREATE VIRTUAL TABLE t USING fts5(text, tokenize="{TOKENIZER}")')
        self.db.executemany("INSERT INTO t(rowid, text) VALUES (?, ?)", enumerate(texts))

    def search(self, query: str, limit: int) -> list[T]:
        match = fts_query(query)
        if match is None:
            return []
        rows = self.db.execute(
            "SELECT rowid FROM t WHERE t MATCH ? ORDER BY rank, rowid LIMIT ?", (match, limit)
        )
        return [self.ids[row[0]] for row in rows]
