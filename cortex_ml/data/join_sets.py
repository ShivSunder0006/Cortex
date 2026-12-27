"""Joins training sets made by hard_negatives.py into one, so that a run needs only one pair of files.

    python -m cortex_ml.data.join_sets data/train data/forum --out data/joined

With `--at-most` and `--wrong` only a part is taken, and passages that no row needs are left out:

    python -m cortex_ml.data.join_sets data/joined data/open --out data/wide --at-most squad=30000 --wrong 1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.train.common import write_report

FILES = ("hard.jsonl", "passages.jsonl")


def digests(folder: Path) -> dict[str, str]:
    return {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in FILES}


def join(folders: list[Path], out: Path) -> dict[str, int]:
    """Rows name passages by line number, so the numbers move by the passages that come before."""
    out.mkdir(parents=True, exist_ok=True)
    before, rows = 0, Counter()
    with (
        (out / "hard.jsonl").open("w", encoding="utf-8", newline="\n") as hard,
        (out / "passages.jsonl").open("w", encoding="utf-8", newline="\n") as passages,
    ):
        for folder in folders:
            for row in read_jsonl(folder / "hard.jsonl"):
                row |= {"right": row["right"] + before, "wrong": [i + before for i in row["wrong"]]}
                hard.write(json.dumps(row, ensure_ascii=False) + "\n")
                rows[row["source"]] += 1
            texts = read_jsonl(folder / "passages.jsonl")
            passages.writelines(json.dumps(t, ensure_ascii=False) + "\n" for t in texts)
            before += len(texts)
    return dict(rows)


def join_part(folders: list[Path], out: Path, at_most: dict[str, int], wrong: int, seed: int) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    rows, passages = [], []
    for folder in folders:
        found = [r for r in read_jsonl(folder / "hard.jsonl") if len(r["wrong"]) >= wrong]
        for source, most in at_most.items():
            own = [i for i, r in enumerate(found) if r["source"] == source]
            dropped = set(random.Random(seed).sample(own, max(0, len(own) - most)))
            found = [r for i, r in enumerate(found) if i not in dropped]
        texts, places = read_jsonl(folder / "passages.jsonl"), {}
        for r in found:
            for i in (r["right"], *r["wrong"][:wrong]):
                if i not in places:
                    places[i] = len(passages)
                    passages.append(texts[i])
            rows.append(r | {"right": places[r["right"]], "wrong": [places[i] for i in r["wrong"][:wrong]]})
    for name, lines in zip(FILES, (rows, passages), strict=True):
        with (out / name).open("w", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)
    return dict(Counter(r["source"] for r in rows))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=Path("reports/data/joined.json"))
    parser.add_argument("--at-most", nargs="*", default=[], metavar="SOURCE=ROWS")
    parser.add_argument("--wrong", type=int, help="wrong passages per row, all others are left out")
    parser.add_argument("--seed", type=int, default=13)
    args = parser.parse_args()
    if args.at_most and args.wrong is None:
        parser.error("--at-most needs --wrong")
    made_from = {f"{f.name}/{n}": d for f in args.folders for n, d in digests(f).items()}
    config = {"folders": [f.as_posix() for f in args.folders]}
    if args.wrong is None:
        rows = join(args.folders, args.out)
    else:
        at_most = {source: int(most) for source, most in (item.split("=") for item in args.at_most)}
        rows = join_part(args.folders, args.out, at_most, args.wrong, args.seed)
        config |= {"at_most": at_most, "wrong": args.wrong, "seed": args.seed}
    write_report(args.report, config, made_from=made_from, rows=rows, sha256=digests(args.out))
    print(rows)


if __name__ == "__main__":
    main()
