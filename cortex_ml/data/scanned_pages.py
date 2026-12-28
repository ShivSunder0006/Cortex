"""The pages of experiment J: made-up texts in fixtures/pages become web pages, transcripts and questions.

    python -m cortex_ml.data.scanned_pages --out runs/pages

It writes `pages.jsonl` with the exact texts, a picture of each page, PDFs of the digital ones and `print.pdf`
with the pages for the phone photos. Edge draws them. The rules are in docs/adr/0009-reading-pdfs.md.
"""

from __future__ import annotations

import argparse
import html
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

FILES = ("notes", "articles", "tables", "worksheets", "digital")
FONTS = {"Noto Serif Devanagari": "NotoSerifDevanagari.ttf", "Kalam": "Kalam-Regular.ttf"}
STYLE = """@page{size:A4;margin:0}
*{box-sizing:border-box}
body{margin:0;color:#111;-webkit-print-color-adjust:exact}
.page{width:210mm;height:297mm;padding:22mm 20mm;overflow:hidden;page-break-after:always;position:relative;
  font-size:12.5pt;line-height:1.5}
h1{font-size:19pt;line-height:1.3;margin:0 0 6mm}
p{margin:0 0 4mm;white-space:pre-line}.right{text-align:right}
.cols{column-count:2;column-gap:9mm;font-size:11.5pt}
table{border-collapse:collapse;width:100%;margin:2mm 0 6mm}
td,th{border:.3mm solid #555;padding:1.8mm 2.5mm;text-align:left}
.formula{margin:3mm 0 4mm 12mm;font-size:14pt}
.number{position:absolute;right:8mm;bottom:6mm;font:9pt Arial;color:#777}"""


def table_of(block: dict) -> list[list[str]]:
    """Amounts are calculated, so that no made-up invoice is wrong."""
    if "table" in block:
        return [[str(cell) for cell in row] for row in block["table"]]
    whole = all(price == int(price) for _, _, price in block["items"])
    show = (lambda v: f"{v:,.0f}" if v == round(v) else f"{v:,.2f}") if whole else (lambda v: f"{v:,.2f}")
    rows = [block["head"]] + [[n, f"{q:g}", show(p), show(round(q * p, 2))] for n, q, p in block["items"]]
    net = round(sum(q * p for _, q, p in block["items"]), 2)
    net_name, total_name = block["total"]
    if "tax" in block:
        name, rate = block["tax"]
        tax = round(net * rate + 1e-9, 2)
        rows += [[net_name, "", "", show(net)], [name, "", "", show(tax)]]
        net = round(net + tax, 2)
    return [*rows, [total_name, "", "", block["currency"] + show(net)]]


def draw(page: dict, number: str = "") -> str:
    parts, title = [], ""
    for block in page["blocks"]:
        if "title" in block:
            title = f"<h1>{html.escape(block['title'])}</h1>"
        elif "text" in block:
            parts.append(f"<p>{html.escape(block['text'])}</p>")
        elif "right" in block:
            parts.append(f'<p class="right">{html.escape(block["right"])}</p>')
        elif "formula" in block:
            parts.append(f'<div class="formula">{html.escape(block["formula"])}</div>')
        else:
            head, *rows = table_of(block)
            cells = "".join(f"<th>{html.escape(c)}</th>" for c in head)
            body = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in rows)
            parts.append(f"<table><tr>{cells}</tr>{body}</table>")
    text = "".join(parts)
    if page.get("columns"):
        text = f'<div class="cols">{text}</div>'
    fallback = '"Nirmala UI","Cambria Math",sans-serif'
    family = html.escape(f'"{page["font"]}",{fallback}')
    mark = f'<div class="number">{number}</div>' if number else ""
    return f'<section class="page" style="font-family:{family}">{title}{text}{mark}</section>'


def transcript(page: dict) -> list[dict]:
    """The blocks in reading order. A table is one block with its cells."""
    blocks = []
    for block in page["blocks"]:
        kind = next(k for k in ("title", "text", "right", "formula", "table", "items") if k in block)
        if kind in ("table", "items"):
            cells = table_of(block)
            text = "\n".join(" ".join(filter(None, row)) for row in cells)
            blocks.append({"kind": "table", "cells": cells, "text": text})
        else:
            blocks.append({"kind": "text" if kind == "right" else kind, "text": block[kind]})
    return blocks


def read_pages(folder: Path) -> list[dict]:
    pages = []
    for name in FILES:
        for page in yaml.safe_load((folder / f"{name}.yaml").read_text(encoding="utf-8")):
            blocks = transcript(page)
            whole = "\n\n".join(b["text"] for b in blocks)
            for query in page["queries"]:
                if query["a"].lower() not in whole.lower():
                    raise ValueError(f"{page['id']}: the page does not contain the answer {query['a']!r}")
            use, *capture, language, _ = page["id"].split("-")
            pages.append(page | {
                "use": use, "capture": capture[0] if capture else "digital", "language": language,
                "transcript": blocks, "text": whole,
            })  # fmt: skip
    if len({p["id"] for p in pages}) != len(pages):
        raise ValueError("two pages have the same id")
    return pages


def edge(browser: Path, page: Path, out: Path) -> None:
    """A PDF or a picture with 192 dots per inch, depending on the name of the file."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        kind = "print-to-pdf" if out.suffix == ".pdf" else "screenshot"
        subprocess.run(
            [browser, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--hide-scrollbars",
             f"--user-data-dir={profile}", "--force-device-scale-factor=2", "--window-size=794,1123",
             f"--{kind}={out.resolve()}", page.resolve().as_uri()],
            check=True, capture_output=True, timeout=120,
        )  # fmt: skip
    if not out.exists():
        raise RuntimeError(f"Edge did not write {out}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pages", type=Path, default=Path("fixtures/pages"))
    parser.add_argument("--out", type=Path, default=Path("runs/pages"))
    parser.add_argument(
        "--browser",
        type=Path,
        default=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    )
    args = parser.parse_args()
    pages = read_pages(args.pages)
    for name in ("html", "pictures", "pdf"):
        (args.out / name).mkdir(parents=True, exist_ok=True)
    faces = "".join(
        f"@font-face{{font-family:'{name}';src:url('{(args.out / 'fonts' / file).resolve().as_uri()}')}}"
        for name, file in FONTS.items()
    )
    start = f"<!doctype html><meta charset=utf-8><title>Pages</title><style>{faces}{STYLE}</style>"
    photos = [p for p in pages if p["capture"] == "photo"]
    for page in pages:
        (args.out / "html" / f"{page['id']}.html").write_text(start + draw(page), encoding="utf-8")
    printed = "".join(draw(p, str(i)) for i, p in enumerate(photos, 1))
    (args.out / "print.html").write_text(start + printed, encoding="utf-8")
    keys = ("id", "use", "capture", "language", "transcript", "text", "queries")
    lines = [json.dumps({k: p[k] for k in keys}, ensure_ascii=False) for p in pages]
    (args.out / "pages.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    work = [(args.out / "print.html", args.out / "print.pdf")]
    for page in pages:
        source = args.out / "html" / f"{page['id']}.html"
        work.append((source, args.out / "pictures" / f"{page['id']}.png"))
        if page["capture"] == "digital":
            work.append((source, args.out / "pdf" / f"{page['id']}.pdf"))
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda w: edge(args.browser, *w), work))
    print(f"{len(pages)} pages, {len(photos)} of them to print")


if __name__ == "__main__":
    main()
