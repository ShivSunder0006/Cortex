"""Check that an encoder gives the same vectors in llama.cpp on a phone as in PyTorch.

This is the Phase 0 gate for dropping ONNX Runtime (docs/adr/0002). It compares token IDs exactly
and vectors by cosine similarity.

    uv run --extra train python -m cortex_ml.export.encoder_parity \\
        --hf models/hf/granite-embedding-small --gguf models/granite-embedding-small-f16.gguf --pooling CLS
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np

from cortex_ml.device import Device

THRESHOLD = 0.999

EDGE_CASES = [
    "a",
    " leading space",
    "trailing space ",
    "tab\tand\nnewline",
    "MiXeD CaSe",
    "3.14159 and 1,000,000",
    "naïve café résumé",
    "नमस्ते दुनिया",
    "日本語のテキスト",
    "emoji 👩‍💻 and 🇮🇳",
    "https://example.com/a?b=c&d=e#f",
    "def f(x):\n    return x ** 2  # square",
    "x = {'key': [1, 2, 3]}",
    "C++ && C# || F#",
    "e\u0301 vs \u00e9",
    "\u201ccurly\u201d \u2018quotes\u2019 \u2014 dashes \u2013 and \u2026 dots",
    "[MASK] [CLS] [SEP]",
    "<|endoftext|> is not special here",
    "∑ x² ≤ ∞",
    "a" * 300,
]


def sample_texts(sources: list[Path], count: int) -> list[str]:
    """Edge cases plus passages of varied length, always the same for the same files."""
    words = " ".join(p.read_text(encoding="utf-8") for p in sources).split(" ")
    texts, start, step = list(EDGE_CASES), 0, 0
    lengths = [4, 12, 30, 70, 150, 220]
    while len(texts) < count:
        size = lengths[step % len(lengths)]
        texts.append(" ".join(words[start : start + size]))
        start = (start + size) % max(1, len(words) - max(lengths))
        step += 1
    return texts[:count]


def torch_vectors(
    folder: Path, texts: list[str], pooling: str, max_tokens: int
) -> list[tuple[list[int], np.ndarray]]:
    import torch
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(folder)
    model = AutoModel.from_pretrained(folder, dtype=torch.float32).eval()
    out = []
    with torch.inference_mode():
        for text in texts:
            # Documents are data: text that looks like a special token must stay plain text.
            ids = tokenizer(text, truncation=True, max_length=max_tokens, split_special_tokens=True)[
                "input_ids"
            ]
            hidden = model(input_ids=torch.tensor([ids])).last_hidden_state[0]
            vector = {"CLS": hidden[0], "MEAN": hidden.mean(0), "NONE": hidden.flatten()}[pooling]
            out.append((ids, vector.numpy()))
    return out


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def compare(
    expected: list[tuple[list[int], np.ndarray]], actual: list[dict], texts: list[str], pooling: str
) -> dict:
    token_mismatches, similarities = [], []
    for text, (ids, vector), item in zip(texts, expected, actual, strict=True):
        if ids != item["tokens"]:
            token_mismatches.append({"text": text[:80], "expected": ids[:20], "actual": item["tokens"][:20]})
            continue
        other = np.asarray(item["vector"], dtype=np.float32)
        if pooling == "NONE":
            # Every token vector has to match, so the worst token counts.
            rows, others = vector.reshape(len(ids), -1), other.reshape(len(ids), -1)
            similarities.append(min(cosine(a, b) for a, b in zip(rows, others, strict=True)))
        else:
            similarities.append(cosine(vector, other))
    return {
        "texts": len(texts),
        "token_mismatches": len(token_mismatches),
        "mismatch_examples": token_mismatches[:5],
        "cosine_min": min(similarities, default=0.0),
        "cosine_mean": float(np.mean(similarities)) if similarities else 0.0,
        "passed": not token_mismatches and min(similarities, default=0.0) >= THRESHOLD,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--hf", type=Path, required=True)
    parser.add_argument("--gguf", type=Path, required=True)
    parser.add_argument("--pooling", choices=["CLS", "MEAN", "NONE"], required=True)
    parser.add_argument("--texts", type=int, default=200)
    parser.add_argument("--max-tokens", type=int, default=512)
    parser.add_argument("--serial")
    parser.add_argument("--out", type=Path, default=Path("reports/parity"))
    args = parser.parse_args()

    texts = sample_texts([Path("PROJECT_CONTEXT.md"), Path("docs/plans/roadmap.md")], args.texts)
    expected = torch_vectors(args.hf, texts, args.pooling, args.max_tokens)

    device = Device.pick(args.serial)
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "parity_texts.json"
        file.write_text(json.dumps(texts), encoding="utf-8")
        device.shell("rm -f /data/local/tmp/cortex/parity_texts.json")
        remote_texts = device.push(file)
    result = device.run_harness(
        mode="embed",
        model=device.push(args.gguf),
        texts=remote_texts,
        pooling=args.pooling,
        ctx=args.max_tokens,
    )

    report = {
        "gguf": args.gguf.name,
        "pooling": args.pooling,
        "threshold": THRESHOLD,
        "device": result["device"],
        "cpu_features": result["cpu_features"],
        "ms_per_text": result["total_ms"] / len(texts),
        "memory_end": result["memory_end"],
        **compare(expected, result["items"], texts, args.pooling),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    name = f"{args.gguf.stem}__{args.pooling.lower()}__{result['device'].lower().replace(' ', '-')}.json"
    (args.out / name).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=True))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
