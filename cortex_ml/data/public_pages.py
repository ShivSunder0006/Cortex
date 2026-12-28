"""Choose real pages and phone photos for experiment J from MDPBench, before any reader has seen them.

    python -m cortex_ml.data.public_pages --labels runs/mdp/public.json
    python -m cortex_ml.data.public_pages --labels runs/mdp/public.json --check
    python -m cortex_ml.data.public_pages --pdfs runs/pdf

The second one checks the questions in public_queries.yaml. The third chooses the digital pages
from the PDFs of the parser check.

MDPBench (Delores-Lin/MDPBench, Apache-2.0) has each page once clean and three times photographed. Only the
file names go into the repository, because the pages themselves come from books and magazines of others.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import yaml

REVISION = "b17f061400"
SEED = 9
LETTERS = (300, 6000)  # Fewer is only a picture or a table without text, more is a whole newspaper sheet.
LEFT_OUT = ("note", "comicbook")  # Handwriting and speech bubbles are not what the reader is for.
PDFS = ("arxiv-attention", "arxiv-two-columns", "irs-form", "nist")
WORDS = 100  # Covers and pages with only a picture say nothing about the parser.
COUNT = {"photo": 10, "clean": 2}  # for each language


def choose(labels: list[dict]) -> list[dict]:
    pages = defaultdict(list)
    for item in labels:
        name = item["page_info"]["image_path"]
        if match := re.match(r"(en|hi)_([a-z]+)_\d+(?=[_.])", name):
            pages[match[0], match[1], match[2]].append(item)
    groups = {"en": defaultdict(list), "hi": defaultdict(list)}
    for (page, language, kind), items in sorted(pages.items()):
        clean = min(items, key=lambda i: len(i["page_info"]["image_path"]))
        letters = sum(len(a.get("text") or "") for a in clean["layout_dets"])
        if kind not in LEFT_OUT and LETTERS[0] <= letters <= LETTERS[1]:
            groups[language][kind].append((page, clean, [i for i in items if i is not clean]))
    rng, chosen = random.Random(SEED), []
    for language, kinds in groups.items():
        for found in kinds.values():
            rng.shuffle(found)
        # One of each kind in turn, so that the many books do not push out the rest.
        turns = [
            found[i]
            for i in range(max(map(len, kinds.values())))
            for found in kinds.values()
            if i < len(found)
        ]
        wanted = ["photo"] * COUNT["photo"] + ["clean"] * COUNT["clean"]
        for capture, (page, clean, photos) in zip(wanted, turns, strict=False):
            item = clean if capture == "clean" else rng.choice(photos)
            chosen.append(
                {
                    "id": page,
                    "capture": capture,
                    "language": language,
                    "file": item["page_info"]["image_path"],
                }
            )
    return chosen


def choose_digital(pages: dict[str, list[str]], each: int = 4) -> dict[str, list[int]]:
    """The same number of pages from each PDF, counted from 1."""
    rng = random.Random(SEED)
    return {
        name: sorted(rng.sample([i for i, text in enumerate(texts, 1) if len(text.split()) >= WORDS], each))
        for name, texts in pages.items()
    }


def plain(text: str) -> str:
    """The checked texts lack many spaces, so spaces do not count."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).lower()


def wrong_queries(queries: dict[str, list[dict]], texts: dict[str, str]) -> list[str]:
    """Each page needs two questions of its own whose answers are on it."""
    wrong = [f"{page}: no questions" for page in texts.keys() - queries.keys()]
    wrong += [f"{page}: not a chosen page" for page in queries.keys() - texts.keys()]
    for page in queries.keys() & texts.keys():
        if len({q["q"] for q in queries[page]}) != 2:
            wrong.append(f"{page}: not two questions")
        wrong += [
            f"{page}: {q['a']!r} is not there" for q in queries[page] if plain(q["a"]) not in texts[page]
        ]
    return sorted(wrong)


def page_text(item: dict) -> str:
    return plain(" ".join(a.get(k) or "" for a in item["layout_dets"] for k in ("text", "html", "latex")))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--labels", type=Path)
    source.add_argument("--pdfs", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=Path("fixtures/pages/public.yaml"))
    args = parser.parse_args()
    if args.pdfs:
        read = {n: json.loads((args.pdfs / f"{n}.pdf.json").read_text(encoding="utf-8")) for n in PDFS}
        chosen = choose_digital({n: [text for _, text in pages] for n, pages in read.items()})
        content = [
            {
                "pdf": n,
                "sha256": hashlib.sha256((args.pdfs / f"{n}.pdf").read_bytes()).hexdigest(),
                "pages": p,
            }
            for n, p in chosen.items()
        ]
        file = args.out.with_name("digital_en.yaml")
        file.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8", newline="\n")
        print(f"{sum(map(len, chosen.values()))} digital pages")
        return
    labels = json.loads(args.labels.read_text(encoding="utf-8"))
    if args.check:
        by_file = {item["page_info"]["image_path"]: item for item in labels}
        pages = yaml.safe_load(args.out.read_text(encoding="utf-8"))["pages"]
        texts = {p["id"]: page_text(by_file[p["file"]]) for p in pages}
        queries = yaml.safe_load(args.out.with_name("public_queries.yaml").read_text(encoding="utf-8"))
        for problem in (wrong := wrong_queries(queries, texts)):
            print(problem)
        for page, two in queries.items():
            for q in two:
                also = [p for p, text in texts.items() if p != page and plain(q["a"]) in text]
                if also:
                    print(f"look: {q['a']!r} of {page} is also on {', '.join(also)}")
        print(f"{len(queries)} pages with questions, {len(wrong)} problems")
        raise SystemExit(bool(wrong))
    chosen = choose(labels)
    content = {"dataset": "Delores-Lin/MDPBench", "revision": REVISION, "seed": SEED, "pages": chosen}
    args.out.write_text(
        yaml.safe_dump(content, sort_keys=False, allow_unicode=True), encoding="utf-8", newline="\n"
    )
    print(f"{len(chosen)} pages")


if __name__ == "__main__":
    main()
