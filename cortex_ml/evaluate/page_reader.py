"""Scores experiment J: the text that the phone read from 40 pictures of pages, against the checked texts.

    python -m cortex_ml.evaluate.page_reader --read FOLDER --logs LOG...

`--read` holds the files that read_pages.cpp wrote. The rules are in docs/adr/0009-reading-pdfs.md, the
limits in docs/plans/phase-3.md. The report has numbers only, because the real pages come from books and
magazines of others.
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from html import unescape
from pathlib import Path

import numpy as np
import yaml

from cortex_ml.data.public_pages import plain
from cortex_ml.generation.server import llama_server
from cortex_ml.generation.spans import load_tokenizer
from cortex_ml.retrieval.dense import vector_search
from cortex_ml.retrieval.fusion import CANDIDATES, join
from cortex_ml.retrieval.keyword import KeywordIndex
from cortex_ml.retrieval.text import chunk, clean
from cortex_ml.train.common import write_report

PAGES = Path("fixtures/pages")
LOST = {"scan": 2, "photo": 8}  # questions out of 40 that reading may cost
LIMITS = {"seconds_p95": 5.0, "seconds_max": 30.0, "memory_mb": 400}  # 4 GB phone: 15 s, 3 GB phone: 20 s
GRAM = 5


def letters(text: str) -> str:
    """Spaces do not count, because the checked texts lack many of them."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text))


def errors(a: str, b: str) -> int:
    """Letters to change, add or remove. Bit vectors after Hyyro, exact."""
    if not a:
        return len(b)
    where: dict[str, int] = defaultdict(int)
    for i, c in enumerate(a):
        where[c] |= 1 << i
    full, top = (1 << len(a)) - 1, 1 << (len(a) - 1)
    up, down, n = full, 0, len(a)
    for c in b:
        eq = where.get(c, 0)
        xv = eq | down
        xh = (((eq & up) + up) ^ up) | eq
        plus, minus = down | ~(xh | up) & full, up & xh
        n += bool(plus & top) - bool(minus & top)
        plus, minus = (plus << 1 | 1) & full, minus << 1 & full
        up, down = minus | ~(xv | plus) & full, plus & xv
    return n


def shared(a: str, b: str) -> int:
    """Pieces of five letters that are in both, wherever they are, so the reading order does not count."""
    pieces = [Counter(t[i : i + GRAM] for i in range(len(t) - GRAM + 1)) for t in (a, b)]
    return (pieces[0] & pieces[1]).total()


def checked_text(item: dict) -> str:
    """The parts of a page of MDPBench in reading order. Headers and page numbers go by height."""

    def height(part: dict) -> float:
        return min(part["poly"][1::2])

    parts = [a for a in item["layout_dets"] if a.get("text") or a.get("html") or a.get("latex")]
    ordered = sorted((a for a in parts if a.get("order") is not None), key=lambda a: int(a["order"]))
    first = min(map(height, ordered))
    loose = sorted((a for a in parts if a.get("order") is None), key=height)
    parts = [a for a in loose if height(a) < first] + ordered + [a for a in loose if height(a) >= first]
    texts = []
    for a in parts:
        if a.get("html"):
            rows = re.sub(r"</tr>", "\n", a["html"], flags=re.I)
            texts.append(unescape(re.sub(r"<[^>]+>", " ", rows)))
        else:
            texts.append(a.get("text") or a["latex"])
    return "\n\n".join(texts)


def load_pages(own: Path, labels: Path, pdfs: Path) -> list[dict]:
    pages = []
    for line in own.read_text(encoding="utf-8").splitlines():
        p = json.loads(line)
        if p["capture"] in ("scan", "digital"):
            pages.append(p)
    by_file = {i["page_info"]["image_path"]: i for i in json.loads(labels.read_text(encoding="utf-8"))}
    queries = yaml.safe_load((PAGES / "public_queries.yaml").read_text(encoding="utf-8"))
    for p in yaml.safe_load((PAGES / "public.yaml").read_text(encoding="utf-8"))["pages"]:
        capture = "scan" if p["capture"] == "clean" else "photo"
        pages.append({
            "id": p["id"], "use": p["id"].split("_")[1], "capture": capture, "language": p["language"],
            "text": checked_text(by_file[p["file"]]), "queries": queries[p["id"]],
        })  # fmt: skip
    for pdf in yaml.safe_load((PAGES / "digital_en.yaml").read_text(encoding="utf-8")):
        read = json.loads((pdfs / f"{pdf['pdf']}.pdf.json").read_text(encoding="utf-8"))
        for n in pdf["pages"]:
            state, text = read[n - 1]
            if state != "TEXT":
                raise ValueError(f"page {n} of {pdf['pdf']} was not read as text")
            pages.append({
                "id": f"{pdf['pdf']}-{n}", "use": "digital", "capture": "digital", "language": "en",
                "text": text, "queries": [],
            })  # fmt: skip
    return pages


def ranks(pages: list[dict], texts: list[str], words, server) -> dict[str, list[dict[str, int | None]]]:
    """For each question the place of its page, by the search of the app and by keywords."""
    from cortex_ml.evaluate.search_files import encode  # needs packages that the tests do without

    pieces = [
        (p["id"], c.text)
        for p, text in zip(pages, texts, strict=True)
        for c in chunk(clean(text), lambda t: len(words.encode(t, add_special_tokens=False).ids))
    ]
    owners, searched = [p for p, _ in pieces], [t for _, t in pieces]
    asked = [(p["id"], q["q"]) for p in pages for q in p["queries"]]
    words.enable_truncation(512)
    vectors = encode(server, words, [*searched, *(q for _, q in asked)])
    words.no_truncation()
    split, everything = len(pieces), range(len(pieces))
    near = vector_search(vectors[split:], vectors[:split], everything, CANDIDATES)
    index = KeywordIndex(everything, searched)
    out = defaultdict(list)
    for (page, q), n in zip(asked, near, strict=True):
        k = index.search(q, CANDIDATES)
        row = {}
        for name, found in {"both": join(q, k, n, 2 * CANDIDATES), "keywords": k}.items():
            order = list(dict.fromkeys(owners[i] for i in found))
            row[name] = order.index(page) + 1 if page in order else None
        out[page].append(row)
    return dict(out)


def hits(rows: list[dict], side: str, way: str, limit: int) -> int:
    return sum((r[way] or limit + 1) <= limit for p in rows for r in p[side])


def summary(rows: list[dict]) -> dict:
    total = sum(p["letters"] for p in rows)
    asked = sum(len(p["checked"]) for p in rows)
    out = {
        "pages": len(rows), "questions": asked,
        # Added after the first look at the results: finding a page is easier than reading the answer on it.
        "answers_readable": sum(p["answers_readable"] for p in rows),
        "wrong_letters": sum(p["errors"] for p in rows) / total,
        "missing_pieces": 1 - sum(p["shared"] for p in rows) / sum(p["pieces"] for p in rows),
        "invented_pieces": 1 - sum(p["shared"] for p in rows) / max(1, sum(p["read_pieces"] for p in rows)),
    }  # fmt: skip
    for way in ("both", "keywords"):
        out[way] = {f"hit@{k}": {s: hits(rows, s, way, k) for s in ("checked", "read")} for k in (1, 5)}
    return out


def interval(rows: list[dict], n: int = 10_000) -> list[float]:
    """95% interval of the change in Hit@5, from drawing pages with both questions together."""
    change = np.array([hits([p], "read", "both", 5) - hits([p], "checked", "both", 5) for p in rows])
    asked = np.array([len(p["checked"]) for p in rows])
    draw = np.random.default_rng(0).integers(0, len(rows), (n, len(rows)))
    return np.percentile(change[draw].sum(1) / asked[draw].sum(1), [2.5, 97.5]).tolist()


def exact_parts(page: dict, read: str) -> dict[str, int]:
    """Table rows whose cells are all right on one line, and formulas without any mistake."""
    lines = [letters(line) for line in read.splitlines()]
    out = Counter()
    for block in page.get("transcript", []):
        if block["kind"] == "table":
            wanted = [letters("".join(row)) for row in block["cells"]]
            out.update(table_rows=len(wanted), table_rows_right=sum(w in lines for w in wanted))
        elif block["kind"] == "formula":
            out.update(formulas=1, formulas_right=int(letters(block["text"]) in letters(read)))
    return dict(out)


def speed(logs: list[Path]) -> dict:
    text = [log.read_text(encoding="utf-8") for log in logs]
    seconds = [float(s) for t in text for s in re.findall(r"total ([\d.]+) s", t)]
    memory = max(int(m) for t in text for m in re.findall(r"VmHWM:\s+(\d+) kB", t))
    return {
        "passes": len(logs), "pages_per_pass": len(seconds) / len(logs),
        "seconds_median": float(np.median(seconds)), "seconds_p95": float(np.percentile(seconds, 95)),
        "seconds_max": max(seconds), "memory_mb": memory / 1000,
    }  # fmt: skip


def main() -> None:
    from cortex_ml.evaluate.search_files import OPTIONS

    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--read", type=Path, required=True)
    parser.add_argument("--logs", type=Path, nargs="+", required=True)
    parser.add_argument("--own", type=Path, default=Path("runs/pages/pages.jsonl"))
    parser.add_argument("--labels", type=Path, default=Path("runs/mdp/public.json"))
    parser.add_argument("--pdfs", type=Path, default=Path("runs/pdf"))
    parser.add_argument("--search", type=Path, default=Path("runs/core/granite-q4.gguf"))
    parser.add_argument(
        "--tokenizer", type=Path, default=Path("runs/answer2/answer2/17m-taught/model/tokenizer.json")
    )
    parser.add_argument("--out", type=Path, default=Path("reports/pdf/samsung-sm-s721b.json"))
    parser.add_argument(
        "--seconds", type=float, default=LIMITS["seconds_p95"], help="limit for 95%% of the pages"
    )
    args = parser.parse_args()
    limits = LIMITS | {"seconds_p95": args.seconds}
    pages = load_pages(args.own, args.labels, args.pdfs)
    images = [p for p in pages if p["capture"] != "digital"]
    # The questions about the digital pages are no part of the 80.
    pages = [p if p["capture"] != "digital" else p | {"queries": []} for p in pages]
    read = {p["id"]: (args.read / f"{p['id']}.ppm.txt").read_text(encoding="utf-8") for p in images}
    words = load_tokenizer(str(args.tokenizer))
    with llama_server(args.search, OPTIONS) as server:
        checked = ranks(pages, [p["text"] for p in pages], words, server)
        found = ranks(pages, [read.get(p["id"], p["text"]) for p in pages], words, server)
    rows, parts = [], Counter()
    for p in images:
        a, b = letters(p["text"]), letters(read[p["id"]])
        rows.append({
            "id": p["id"], "use": p["use"], "capture": p["capture"], "language": p["language"],
            "letters": len(a), "errors": errors(a, b), "shared": shared(a, b),
            "pieces": max(1, len(a) - GRAM + 1), "read_pieces": max(0, len(b) - GRAM + 1),
            "checked": checked[p["id"]], "read": found[p["id"]],
            "answers_readable": sum(plain(q["a"]) in plain(read[p["id"]]) for q in p["queries"]),
        })  # fmt: skip
        parts.update(exact_parts(p, read[p["id"]]))
    groups = {"all": rows}
    for key in ("capture", "language", "use"):
        for value in sorted({r[key] for r in rows}):
            groups[f"{key}: {value}"] = [r for r in rows if r[key] == value]
    for capture in LOST:
        for language in ("en", "hi", "mix"):
            if some := [r for r in rows if (r["capture"], r["language"]) == (capture, language)]:
                groups[f"{capture}, {language}"] = some
    result = {"corpus_pages": len(pages), "groups": {n: summary(g) for n, g in groups.items()}}
    result["change_interval"] = {n: interval(groups[n]) for n in ("all", "capture: scan", "capture: photo")}
    result["exact"], result["speed"] = dict(parts), speed(args.logs)
    passed = {}
    for capture, most in LOST.items():
        five = result["groups"][f"capture: {capture}"]["both"]["hit@5"]
        passed[capture] = five["checked"] - five["read"] <= most
    passed |= {name: result["speed"][name] <= most for name, most in limits.items()}
    passed["all_pages"] = result["speed"]["pages_per_pass"] == len(images)
    result["passed"], result["pages"] = passed, rows
    write_report(args.out, {"search": args.search.name, "limits": limits, "lost_questions": LOST}, **result)
    for name, s in result["groups"].items():
        five, one, key = s["both"]["hit@5"], s["both"]["hit@1"], s["keywords"]["hit@5"]
        print(
            f"{name:22} {s['questions']:3} asked  readable {s['answers_readable']:2}"
            f"  hit@5 {five['checked']:2} > {five['read']:2}  hit@1 {one['checked']:2} > {one['read']:2}"
            f"  keywords {key['checked']:2} > {key['read']:2}  wrong {s['wrong_letters']:6.1%}"
            f" missing {s['missing_pieces']:6.1%} invented {s['invented_pieces']:6.1%}"
        )
    print(json.dumps({k: result[k] for k in ("change_interval", "exact", "speed", "passed")}, indent=1))


if __name__ == "__main__":
    main()
