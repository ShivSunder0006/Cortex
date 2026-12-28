"""Compare the pages that the app read from PDFs with another PDF reader.

    uv run --with pypdf python -m scripts.compare_pdf PDF_FOLDER JSON_FOLDER

The JSON files come from RealPdfTest in android/parser. For each document it prints how many words both
readers share, and how many pages have the same number in both: the most similar page of the other reader
is the same one.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path


def words(text: str) -> Counter[str]:
    return Counter(re.findall(r"\w+", unicodedata.normalize("NFKC", text).lower()))


def shared(a: Counter[str], b: Counter[str]) -> float:
    """1 if both have the same words equally often."""
    total = a.total() + b.total()
    return 2 * (a & b).total() / total if total else 1.0


def compare(app: list[str], other: list[str]) -> tuple[float, int, int]:
    """Shared words over all pages, pages with the right number, and pages with enough words to tell."""
    ours, theirs = [words(t) for t in app], [words(t) for t in other]
    total = sum(w.total() for w in ours + theirs)
    common = 2 * sum((a & b).total() for a, b in zip(ours, theirs, strict=True)) / max(total, 1)
    right = checked = 0
    for i, page in enumerate(ours):
        if page.total() < 20:
            continue
        near = range(max(0, i - 5), min(len(theirs), i + 6))
        checked += 1
        right += max(near, key=lambda j: shared(page, theirs[j])) == i
    return common, right, checked


def main() -> None:
    from pypdf import PdfReader

    pdfs, results = map(Path, sys.argv[1:3])
    for file in sorted(results.glob("*.pdf.json")):
        pages = json.loads(file.read_text(encoding="utf-8"))
        other = [page.extract_text() for page in PdfReader(pdfs / file.stem).pages]
        states = dict(Counter(state for state, _ in pages))
        if len(pages) != len(other):
            print(f"{file.stem}: {len(pages)} pages, but the other reader has {len(other)}")
            continue
        common, right, checked = compare([text for _, text in pages], other)
        print(f"{file.stem}: {states}, shared words {common:.1%}, right page {right} of {checked}")


if __name__ == "__main__":
    main()
