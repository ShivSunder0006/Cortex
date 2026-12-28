"""Copy the models used by the llm-native device tests to a phone or emulator.

uv run python scripts/push_test_models.py --serial emulator-5554
"""

from __future__ import annotations

import argparse
from pathlib import Path

from cortex_ml.device import Device

MODELS = [
    "granite-embedding-small-f16.gguf",
    "ettin-encoder-17m-f16.gguf",
    "SmolLM2-135M-Instruct-Q4_K_M.gguf",
]
CORE = ["granite-q4.gguf", "cortex-answer-q6.gguf", "cortex-answer-q6-shared.gguf", "core-words.gguf"]
# The last layer of CortexAnswer.
HEAD = Path("runs/answer2/answer2/17m-taught/model/span_head.safetensors")
TOKENS = Path("runs/golden/tokens.jsonl")  # from cortex_ml/export/golden.py


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--serial")
    parser.add_argument("--folder", type=Path, default=Path("models"))
    parser.add_argument("--core", type=Path, default=Path("runs/core"), help="skipped if not built yet")
    args = parser.parse_args()
    missing = [m for m in MODELS if not (args.folder / m).exists()]
    if missing:
        raise SystemExit(f"Missing in {args.folder}: {', '.join(missing)}")
    device = Device.pick(args.serial)
    for name in MODELS:
        print(device.push(args.folder / name))
    for name in CORE:
        if (args.core / name).exists():
            print(device.push(args.core / name))
    for file in (HEAD, TOKENS):
        if file.exists():
            print(device.push(file))


if __name__ == "__main__":
    main()
