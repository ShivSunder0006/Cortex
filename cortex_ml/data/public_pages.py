"""Choose real pages and phone photos for experiment J from MDPBench, before any reader has seen them.

    python -m cortex_ml.data.public_pages --labels runs/mdp/public.json

MDPBench (Delores-Lin/MDPBench, Apache-2.0) has each page once clean and three times photographed. Only the
file names go into the repository, because the pages themselves come from books and magazines of others.
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

import yaml

REVISION = "b17f061400"
SEED = 9
LETTERS = (300, 6000)  # Fewer is only a picture or a table without text, more is a whole newspaper sheet.
LEFT_OUT = ("note", "comicbook")  # Handwriting and speech bubbles are not what the reader is for.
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


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("fixtures/pages/public.yaml"))
    args = parser.parse_args()
    chosen = choose(json.loads(args.labels.read_text(encoding="utf-8")))
    content = {"dataset": "Delores-Lin/MDPBench", "revision": REVISION, "seed": SEED, "pages": chosen}
    args.out.write_text(
        yaml.safe_dump(content, sort_keys=False, allow_unicode=True), encoding="utf-8", newline="\n"
    )
    print(f"{len(chosen)} pages")


if __name__ == "__main__":
    main()
