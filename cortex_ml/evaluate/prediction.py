"""Measures how well each generator file predicts unseen text, in bits per character. Lower is better.

    uv run --extra data python -m cortex_ml.evaluate.prediction --config configs/trim_vocab.yaml

Bits per character can be compared between files that split text into different pieces. Perplexity cannot.
"trimmed" against "4-bit table" is exact, because both predict the same pieces. Against "original" there is
some noise: llama.cpp scores the second half of every 512 pieces, which is not the same part of the text.
"""

from __future__ import annotations

import argparse
import math
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from tokenizers import Tokenizer

from cortex_ml.data.hub import tokenizer_file
from cortex_ml.export.trim_vocab import file_texts, squad_texts
from cortex_ml.generation.server import IMAGE
from cortex_ml.train.common import write_report

VARIANTS = {"original": "", "trimmed": "-trimmed", "4-bit table": "-trimmed-table4"}
TEXTS = Path("runs/perplexity")
CHARACTERS = 40_000


def measure(gguf: Path, text: Path, pieces: int) -> float:
    command = ["docker", "run", "--rm", "--cap-drop", "ALL"]
    command += ["-v", f"{gguf.parent.resolve()}:/models:ro", "-v", f"{text.parent.resolve()}:/texts:ro"]
    command += [IMAGE, "llama-perplexity", "-m", f"/models/{gguf.name}", "-f", f"/texts/{text.name}"]
    command += ["-c", "512", "-t", "5"]
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    found = re.search(r"Final estimate: PPL = ([\d.]+)", done.stdout + done.stderr)
    if not found:
        raise RuntimeError(f"no result for {gguf.name}:\n{done.stderr[-1500:]}")
    return math.log2(float(found[1])) * pieces / CHARACTERS


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))

    TEXTS.mkdir(parents=True, exist_ok=True)
    # The list also holds short questions. Only paragraphs are used here.
    passages = [t for t in squad_texts(config["squad_commit"], "validation") if len(t) > 200]
    held_out = {
        "encyclopedia": "\n\n".join(passages[:: max(1, len(passages) // 100)])[:CHARACTERS],
        "notes": "\n\n".join(file_texts(config["check_notes"]))[:CHARACTERS],
    }
    for name, text in held_out.items():
        assert len(text) == CHARACTERS, f"{name} is too short"
        (TEXTS / f"{name}.txt").write_text(text, encoding="utf-8", newline="\n")

    jobs = {}
    # Three at a time: each uses 5 threads and up to 1 GB.
    with ThreadPoolExecutor(3) as pool:
        for model, files in config["models"].items():
            source = Path(files["gguf"])
            original = tokenizer_file(model, files["repo"], files["commit"])
            trimmed = source.with_name(f"{source.stem}-trimmed.tokenizer.json")
            for variant, ending in VARIANTS.items():
                tokenizer = Tokenizer.from_file(str(trimmed if ending else original))
                for name, text in held_out.items():
                    gguf = source.with_name(f"{source.stem}{ending}.gguf")
                    pieces = len(tokenizer.encode(text, add_special_tokens=False).ids)
                    job = pool.submit(measure, gguf, TEXTS / f"{name}.txt", pieces)
                    jobs[(model, variant, name)] = job
    results: dict = {}
    for (model, variant, text), job in jobs.items():
        results.setdefault(model, {}).setdefault(text, {})[variant] = job.result()
    for model, texts in results.items():
        for text, r in texts.items():
            r["change_from_trimming"] = r["trimmed"] / r["original"] - 1
            r["change_from_4_bit_table"] = r["4-bit table"] / r["trimmed"] - 1
            print(f"{model}, {text}: " + ", ".join(f"{v} {r[v]:.3f}" for v in VARIANTS), end="")
            print(f" | trimming {r['change_from_trimming']:+.1%}, ", end="")
            print(f"4-bit table {r['change_from_4_bit_table']:+.1%}")
    setup = {"unit": "bits per character", "characters": CHARACTERS, "context": 512}
    write_report(Path("reports/bits_per_character.json"), setup, results=results)


if __name__ == "__main__":
    main()
