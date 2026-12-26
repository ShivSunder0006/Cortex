"""Joins training sets made by hard_negatives.py into one, so that a run needs only one pair of files.

python -m cortex_ml.data.join_sets data/train data/forum --out data/joined
"""

from __future__ import annotations

import argparse
import hashlib
import json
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


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=Path("reports/data/joined.json"))
    args = parser.parse_args()
    made_from = {f"{f.name}/{n}": d for f in args.folders for n, d in digests(f).items()}
    rows = join(args.folders, args.out)
    folders = [f.as_posix() for f in args.folders]
    write_report(args.report, {"folders": folders}, made_from=made_from, rows=rows, sha256=digests(args.out))
    print(rows)


if __name__ == "__main__":
    main()
