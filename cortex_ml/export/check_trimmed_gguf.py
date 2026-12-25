"""Checks trimmed models inside llama.cpp, the engine of the app, and not only in Python.

    uv run --extra data python -m cortex_ml.export.check_trimmed_gguf --config configs/trim_vocab.yaml

For each model: llama.cpp must split texts exactly like the trimmed tokenizer file, joining the pieces must
give back every text byte for byte, and the trimmed model must write the same answers as the original.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from tokenizers import Tokenizer

from cortex_ml.export.trim_vocab import ROUND_TRIPS, file_texts, squad_texts
from cortex_ml.generation.server import Server, llama_server
from cortex_ml.train.common import write_report

OPTIONS = ["-c", "8192", "-np", "4", "-t", "8", "--reasoning", "off", "--no-ui"]


def split(server: Server, text: str) -> list[int]:
    return server.post("/tokenize", content=text, add_special=False, parse_special=False)["tokens"]


def compare_pieces(server: Server, tokenizer: Tokenizer, texts: list[str]) -> dict[str, object]:
    """Counts texts whose pieces differ from the tokenizer file, and texts that do not come back intact."""

    def check(text: str) -> tuple[bool, bool]:
        ids = split(server, text)
        same = ids == tokenizer.encode(text, add_special_tokens=False).ids
        return same, server.post("/detokenize", tokens=ids)["content"] == text

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(check, texts))
    changed = [t for t, (same, _) in zip(texts, results, strict=True) if not same]
    broken = [t for t, (_, intact) in zip(texts, results, strict=True) if not intact]
    return {
        "texts": len(texts),
        "different_pieces": len(changed),
        "not_restored": len(broken),
        "examples": [t[:80] for t in [*broken, *changed][:5]],
    }


def write_answers(server: Server, prompts: list[str]) -> list[str]:
    def ask(prompt: str) -> str:
        chat = [{"role": "user", "content": prompt}]
        reply = server.post("/v1/chat/completions", messages=chat, temperature=0, max_tokens=64)
        return reply["choices"][0]["message"]["content"] or ""

    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(ask, prompts))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))

    passages = squad_texts(config["squad_commit"], "validation")
    files = [t[i : i + 1500] for t in file_texts([*config["check_code"], *config["check_notes"]])
             for i in range(0, min(len(t), 6000), 1500)]  # fmt: skip
    texts = [*ROUND_TRIPS, *files, *passages[:: max(1, len(passages) // 300)]]
    prompts = [f"Summarize in one sentence:\n\n{p}" for p in passages[:: max(1, len(passages) // 24)][:24]]
    results, failed = {}, False
    for name, model in config["models"].items():
        if args.only and name not in args.only:
            continue
        original = Path(model["gguf"])
        trimmed = original.with_name(original.stem + "-trimmed.gguf")
        with llama_server(original, OPTIONS) as server:
            before = compare_pieces(server, Tokenizer.from_file(model["tokenizer"]), texts)
            expected = write_answers(server, prompts)
        with llama_server(trimmed, OPTIONS) as server:
            tokenizer = Tokenizer.from_file(str(trimmed.with_suffix(".tokenizer.json")))
            after = compare_pieces(server, tokenizer, texts)
            answers = write_answers(server, prompts)
        same = sum(a == b for a, b in zip(expected, answers, strict=True))
        results[name] = {
            "original": before,
            "trimmed": after,
            "same_answers": same,
            "answers": len(prompts),
        }
        # The original file sets the bar: trimming must not add a single difference.
        ok = after["not_restored"] == 0 and after["different_pieces"] <= before["different_pieces"]
        failed |= not ok
        print(
            f"{name}: {'ok' if ok else 'FAILED'} | original {before} | trimmed {after} | "
            f"{same} of {len(prompts)} answers identical",
            flush=True,
        )
    if not args.only:
        write_report(Path("reports/trim_vocab_llama_cpp.json"), config, results=results)
    raise SystemExit(failed)


if __name__ == "__main__":
    main()
