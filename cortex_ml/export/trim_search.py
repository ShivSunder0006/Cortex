"""Makes the two encoder files of the Core pack smaller: fewer word pieces, and 4 bits for everything.

    python -m cortex_ml.export.trim_search --config configs/trim_search.yaml

The encoders are English already, so removing pieces for other languages is not enough. The most common
pieces are kept, up to a fixed number. A removed piece is written with several smaller ones, so any text
still works.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import yaml

from cortex_ml.export.trim_vocab import (
    ROUND_TRIPS,
    _pairs,
    byte_pieces,
    check_round_trips,
    count_pieces,
    file_texts,
    save_kept,
    trim_gguf,
    trim_tokenizer,
    with_parents,
)


def shares(groups: Sequence[Counter[int]]) -> dict[int, float]:
    """How common each piece is, on average over the groups. Large groups count no more than small ones."""
    out: Counter[int] = Counter()
    for counts in groups:
        total = sum(counts.values())
        for i, n in counts.items():
            out[i] += n / total / len(groups)
    return dict(out)


def select_common(spec: dict, share: dict[int, float], limit: int) -> list[int]:
    """At most `limit` pieces: special tokens, single bytes, then the most common ones with their parts."""
    vocab: dict[str, int] = spec["model"]["vocab"]
    merges = _pairs(spec["model"]["merges"])
    added = {t["id"] for t in spec["added_tokens"]}
    by_id = {i: piece for piece, i in vocab.items()}
    # Pieces never seen come last, lower numbers first, because tokenizers number common pieces first.
    ranked = [by_id[i] for i in sorted(by_id, key=lambda i: (-share.get(i, 0.0), i))]
    base = byte_pieces() & vocab.keys()

    def kept(count: int) -> set[int]:
        return {vocab[p] for p in with_parents(base | set(ranked[:count]), merges)} | added

    low, high = 0, len(ranked)
    if len(kept(0)) > limit:
        raise ValueError(f"{limit} pieces are fewer than the special tokens and bytes")
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if len(kept(middle)) <= limit else (low, middle - 1)
    return sorted(kept(low))


def line_texts(file: Path, every: int) -> list[str]:
    with file.open(encoding="utf-8") as lines:
        rows = [json.loads(line) for i, line in enumerate(lines) if i % every == 0]
    return [f"{r['title']}\n{r['text']}" if r["title"] else r["text"] for r in rows]


def quantize(source: Path, target: Path) -> None:
    from cortex_ml.generation.server import IMAGE

    command = ["docker", "run", "--rm", "-v", f"{source.parent.resolve()}:/w", IMAGE, "llama-quantize"]
    command += ["--token-embedding-type", "q4_0", f"/w/{source.name}", f"/w/{target.name}", "Q4_0", "8"]
    done = subprocess.run(command, capture_output=True, text=True, errors="replace")
    if done.returncode:
        raise RuntimeError(done.stderr[-2000:])


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))

    from tokenizers import Tokenizer

    from cortex_ml.data.hub import tokenizer_file

    raw = tokenizer_file(**config["tokenizer"]).read_text(encoding="utf-8")
    spec, original = json.loads(raw), Tokenizer.from_str(raw)
    original.no_truncation()
    source = config["count"]
    groups = [line_texts(Path(source[g]["file"]), source[g]["every"]) for g in ("passages", "notes")]
    counts = [count_pieces(original, texts) for texts in [*groups, file_texts(source["code"])]]
    del groups
    kept = select_common(spec, shares(counts), config["pieces"])
    save_kept(Path(config["kept"]), kept)
    trimmed_spec = trim_tokenizer(spec, kept)
    check_round_trips(original, Tokenizer.from_str(json.dumps(trimmed_spec)), ROUND_TRIPS)

    out = Path(config["out"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "tokenizer.json").write_text(json.dumps(trimmed_spec, ensure_ascii=False), encoding="utf-8")
    total = 0
    for name, file in config["files"].items():
        full, small = out / f"{name}-trimmed-f16.gguf", out / f"{name}-trimmed-q4.gguf"
        trim_gguf(Path(file), full, kept)
        quantize(full, small)
        total += small.stat().st_size
        print(f"{small}: {small.stat().st_size / 1e6:.2f} MB")
    print(f"{len(kept):,} pieces, together {total / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
