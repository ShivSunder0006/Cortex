"""Removes word pieces a model does not need for English and code, to make its file smaller.

A multilingual model spends 28 to 42% of its file on its word table, and most rows are for other languages.
Method, after "The Vocabulary Tax" (arXiv 2611.19913):

1. Count which pieces appear in English text and code. Also take the plain-ASCII pieces with a low number:
   tokenizers number their pieces from common to rare, so these are common in general.
2. Keep those, every special token, and every single byte. Any text can then still be written, only
   with more pieces when it is not English.
3. Also keep the two parts each kept piece is merged from, again and again. Without this step a kept
   piece could never be produced, because the tokenizer builds pieces from smaller ones.

The kept rows are copied unchanged, so the model computes the same thing for the same pieces. A second file
also stores the word table at 4 bits instead of 6 or 8. That one does change the numbers a little.

    uv run --extra train --extra data python -m cortex_ml.export.trim_vocab --config configs/trim_vocab.yaml

The chosen pieces are saved in configs/vocab and reused, because fine-tuning and every later export need
exactly the same ones. `--select` chooses them again.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import sysconfig
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path

import yaml

CHOSEN = Path("configs/vocab")
LLAMA_CPP = Path(__file__).resolve().parents[2] / "third_party" / "llama.cpp"
UNUSED = 5  # gguf.TokenType.UNUSED: rows that only pad the table to a round size

ROUND_TRIPS = [
    "नमस्ते दुनिया, यह एक परीक्षण है।",
    "emoji 👩‍💻 🇮🇳 👍🏽 done",
    "日本語のテキスト、中文文本、한국어",
    "Привет, мир! שלום مرحبا",
    "def f(x):\n    return {'a': x ** 2, \"b\": [1, 2]}  # ∑ x² ≤ ∞\n",
    "SELECT * FROM t WHERE a <> 'ü' AND b >= 1e-9;\t\t\r\n",
    "naïve café, Ångström, Dvořák, £5, €10, 20 °C, ½",
    "https://example.com/a?b=c&d=%20#f  C:\\path\\file.txt",
    "\u0000\u0001 control \ufffd",
]


def _pairs(merges: Iterable) -> list[tuple[str, str]]:
    return [tuple(m.split(" ")) if isinstance(m, str) else tuple(m) for m in merges]


def byte_pieces() -> set[str]:
    """The 256 characters that stand for single bytes in GPT-2 style vocabularies."""
    from tokenizers.pre_tokenizers import ByteLevel

    return set(ByteLevel.alphabet())


def with_parents(keep: set[str], merges: Sequence[tuple[str, str]]) -> set[str]:
    parents = {a + b: (a, b) for a, b in merges}
    closed, todo = set(keep), list(keep)
    while todo:
        for part in parents.get(todo.pop(), ()):
            if part not in closed:
                closed.add(part)
                todo.append(part)
    return closed


def count_pieces(tokenizer, texts: Sequence[str]) -> Counter[int]:
    counts: Counter[int] = Counter()
    for start in range(0, len(texts), 1000):
        for encoding in tokenizer.encode_batch(list(texts[start : start + 1000]), add_special_tokens=False):
            counts.update(encoding.ids)
    return counts


def is_plain(piece: str) -> bool:
    """Only printable ASCII, plus space, newline, tab and return as GPT-2 vocabularies write them."""
    return all("!" <= c <= "~" or c in "\u0120\u010a\u0109\u010d" for c in piece)


def select(spec: dict, counts: Counter[int], min_count: int, plain_below: int) -> list[int]:
    """The IDs to keep, in their original order."""
    vocab: dict[str, int] = spec["model"]["vocab"]
    merges = _pairs(spec["model"]["merges"])
    added = {t["id"] for t in spec["added_tokens"]}
    by_id = {i: piece for piece, i in vocab.items()}
    # A piece that no merge produces and that is not a byte can never appear, so it is not kept.
    seen = {by_id[i] for i, n in counts.items() if n >= min_count and i in by_id}
    seen |= {p for p, i in vocab.items() if i < plain_below and is_plain(p)}
    pieces = with_parents(seen | (byte_pieces() & vocab.keys()), merges)
    return sorted({vocab[p] for p in pieces} | added)


def save_kept(file: Path, kept: Sequence[int]) -> None:
    """Writes piece numbers as ranges, such as "0-255" and "300"."""
    lines, start = [], 0
    for i in range(1, len(kept) + 1):
        if i == len(kept) or kept[i] != kept[i - 1] + 1:
            first, last = kept[start], kept[i - 1]
            lines.append(str(first) if first == last else f"{first}-{last}")
            start = i
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(" ".join(lines) + "\n", encoding="utf-8", newline="\n")


def load_kept(file: Path) -> list[int]:
    kept = []
    for part in file.read_text(encoding="utf-8").split():
        first, _, last = part.partition("-")
        kept += range(int(first), int(last or first) + 1)
    return kept


def trim_tokenizer(spec: dict, kept: Sequence[int]) -> dict:
    """The same tokenizer.json with fewer pieces and new IDs."""
    new_id = {old: new for new, old in enumerate(kept)}
    out = copy.deepcopy(spec)
    vocab = {p: new_id[i] for p, i in spec["model"]["vocab"].items() if i in new_id}
    out["model"]["vocab"] = vocab
    out["model"]["merges"] = [
        [a, b] for a, b in _pairs(spec["model"]["merges"]) if a in vocab and b in vocab and a + b in vocab
    ]
    for token in out["added_tokens"]:
        token["id"] = new_id[token["id"]]
    _renumber(out.get("post_processor"), new_id)
    return out


def _renumber(node: object, new_id: dict[int, int]) -> None:
    """Special token IDs also appear inside the post-processor, as lists called `ids`."""
    if isinstance(node, dict):
        if isinstance(node.get("ids"), list):
            node["ids"] = [new_id[i] for i in node["ids"]]
        for value in node.values():
            _renumber(value, new_id)
    elif isinstance(node, list):
        for value in node:
            _renumber(value, new_id)


def trim_gguf(source: Path, target: Path, kept: Sequence[int], table_type: str | None = None) -> None:
    """Writes a copy of a GGUF file with only the kept rows of the word table and output table.

    `table_type` names another format for those tables, for example Q4_0. Everything else stays as it is.
    """
    sys.path.insert(0, str(LLAMA_CPP / "gguf-py"))
    import gguf

    reader = gguf.GGUFReader(source)
    tokens = reader.fields["tokenizer.ggml.tokens"].contents()
    kinds = reader.fields["tokenizer.ggml.token_type"].contents()
    if any(kinds[i] == UNUSED for i in kept):
        raise ValueError("the selection contains padding rows")
    new_id = {old: new for new, old in enumerate(kept)}
    keep_text = {tokens[i] for i in kept}
    arch = reader.fields["general.architecture"].contents()

    def change(name: str, value):
        if isinstance(value, list) and name.startswith("tokenizer.") and len(value) == len(tokens):
            return [value[i] for i in kept]
        if name == "tokenizer.ggml.merges":
            pairs = [(m, *m.split(" ")) for m in value]
            return [m for m, a, b in pairs if a in keep_text and b in keep_text and a + b in keep_text]
        if name.startswith("tokenizer.ggml.") and name.endswith("_token_id"):
            return new_id[value]
        if name.endswith("_token_ids"):
            return [new_id[i] for i in value]
        return len(kept) if name == f"{arch}.vocab_size" else value

    writer = gguf.GGUFWriter(target, arch=arch, endianess=reader.endianess)
    for field in reader.fields.values():
        if field.name == "general.architecture" or field.name.startswith("GGUF."):
            continue
        sub_type = field.types[-1] if field.types[0] == gguf.GGUFValueType.ARRAY else None
        writer.add_key_value(
            field.name, change(field.name, field.contents()), field.types[0], sub_type=sub_type
        )

    rows = list(kept)
    tables = []
    for tensor in reader.tensors:
        # Compressed rows are stored one after another, so whole rows can be copied as they are.
        is_table = tensor.name in ("token_embd.weight", "output.weight")
        if is_table and tensor.data.shape[0] != len(tokens):
            raise ValueError(f"{tensor.name} has {tensor.data.shape[0]} rows for {len(tokens)} pieces")
        data, kind = tensor.data[rows] if is_table else tensor.data, tensor.tensor_type
        if is_table and table_type:
            new_kind = gguf.GGMLQuantizationType[table_type]
            data, kind = gguf.quants.quantize(gguf.quants.dequantize(data, kind), new_kind), new_kind
        tables.append(data)
        writer.add_tensor_info(tensor.name, data.shape, data.dtype, data.nbytes, kind)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_ti_data_to_file()
    for data in tables:
        writer.write_tensor_data(data)
    writer.close()


def growth(original, trimmed, texts: Sequence[str]) -> float:
    """How many more pieces the trimmed tokenizer needs. This is also the extra work for the model."""

    def total(tokenizer) -> int:
        return sum(len(e.ids) for e in tokenizer.encode_batch(list(texts), add_special_tokens=False))

    return total(trimmed) / total(original) - 1


def check_round_trips(original, trimmed, texts: Sequence[str]) -> None:
    """The trimmed tokenizer must give back every text exactly as the original one does."""
    for text in texts:
        expected, got = (
            t.decode(t.encode(text, add_special_tokens=False).ids, skip_special_tokens=False)
            for t in (original, trimmed)
        )
        if got != expected:
            raise ValueError(f"text changed after trimming: {text!r} became {got!r}")


def squad_texts(commit: str, split: str) -> list[str]:
    import pyarrow.parquet as pq

    from cortex_ml.data.hub import dataset_file

    file = dataset_file("rajpurkar/squad_v2", commit, f"squad_v2/{split}-00000-of-00001.parquet")
    table = pq.read_table(file, columns=["context", "question"]).to_pydict()
    return [*dict.fromkeys(table["context"]), *table["question"]]


def file_texts(patterns: Sequence[str]) -> list[str]:
    files = sorted({f for p in patterns for f in Path().glob(p)})
    if not files:
        raise ValueError(f"no files match {patterns}")
    return [f.read_text(encoding="utf-8", errors="replace") for f in files]


def stdlib_texts() -> list[str]:
    """Python's own library, as a large sample of code. Its license allows this use."""
    folder = Path(sysconfig.get_path("stdlib"))
    files = sorted([*folder.glob("*.py"), *folder.glob("*/*.py")])
    skipped = {"site-packages", "test", "tests", "idlelib"}
    return [f.read_text(encoding="utf-8", errors="replace") for f in files if not skipped & {*f.parts}]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--select", action="store_true", help="choose the pieces again")
    parser.add_argument("--dry-run", action="store_true", help="report sizes without writing any file")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))

    from tokenizers import Tokenizer

    from cortex_ml.data.hub import tokenizer_file
    from cortex_ml.train.common import write_report

    corpus: list[str] = []
    held_out = {
        "encyclopedia": squad_texts(config["squad_commit"], "validation"),
        "code": file_texts(config["check_code"]),
        "notes": file_texts(config["check_notes"]),
    }
    results = {}
    for name, model in config["models"].items():
        if args.only and name not in args.only:
            continue
        raw = tokenizer_file(name, model["repo"], model["commit"]).read_text(encoding="utf-8")
        spec, original = json.loads(raw), Tokenizer.from_str(raw)
        chosen = CHOSEN / f"{name}.txt"
        if chosen.exists() and not args.select:
            kept = load_kept(chosen)
        else:
            if not corpus:
                corpus = squad_texts(config["squad_commit"], "train") + file_texts(config["count_code"])
                corpus += stdlib_texts()
            kept = select(spec, count_pieces(original, corpus), config["min_count"], config["plain_below"])
            if not args.dry_run:
                save_kept(chosen, kept)
        trimmed_spec = trim_tokenizer(spec, kept)
        trimmed = Tokenizer.from_str(json.dumps(trimmed_spec))
        check_round_trips(original, trimmed, [*ROUND_TRIPS, *(t[:5000] for t in held_out["notes"])])
        total = len(spec["model"]["vocab"]) + sum(
            t["content"] not in spec["model"]["vocab"] for t in spec["added_tokens"]
        )
        result = {
            "pieces_before": total,
            "pieces_after": len(kept),
            "extra_pieces": {k: growth(original, trimmed, v) for k, v in held_out.items()},
        }
        if not args.dry_run:
            source = Path(model["gguf"])
            target = source.with_name(source.stem + "-trimmed.gguf")
            trim_gguf(source, target, kept)
            (target.with_suffix(".tokenizer.json")).write_text(
                json.dumps(trimmed_spec, ensure_ascii=False), encoding="utf-8"
            )
            small_table = source.with_name(source.stem + "-trimmed-table4.gguf")
            trim_gguf(source, small_table, kept, table_type="Q4_0")
            result |= {
                "bytes_before": source.stat().st_size,
                "bytes_after": target.stat().st_size,
                "bytes_with_4_bit_table": small_table.stat().st_size,
            }
        results[name] = result
        extra = ", ".join(f"{k} {v:+.2%}" for k, v in result["extra_pieces"].items())
        size = (
            f" | {result['bytes_before'] / 1e6:.0f} -> {result['bytes_after'] / 1e6:.0f} MB, "
            f"{result['bytes_with_4_bit_table'] / 1e6:.0f} MB with a 4-bit table"
            if "bytes_after" in result
            else ""
        )
        print(f"{name}: {total:,} -> {len(kept):,} pieces{size} | extra pieces: {extra}", flush=True)
    if not args.dry_run and not args.only:
        write_report(Path("reports/trim_vocab.json"), config, results=results)


if __name__ == "__main__":
    main()
