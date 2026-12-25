"""Convert a ModernBERT-style encoder to GGUF, keeping only the encoder body.

Published checkpoints such as Ettin include the word-prediction layer used for pretraining. The app
never uses it, and the llama.cpp converter rejects it, so it is removed first. Task heads are
exported separately.

    uv run --extra train python -m cortex_ml.export.encoder_to_gguf \\
        --hf models/hf/ettin-encoder-17m --out models/ettin-encoder-17m-f16.gguf
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LLAMA_CPP = Path(__file__).resolve().parents[2] / "third_party" / "llama.cpp"
HEAD_PREFIXES = ("head.", "decoder.", "classifier.")

# Without these the model still loads but runs with the wrong attention pattern.
REQUIRED_KEYS = (
    "modern-bert.attention.sliding_window",
    "modern-bert.attention.sliding_window_pattern",
    "modern-bert.rope.freq_base",
    "modern-bert.rope.freq_base_swa",
)


def body_only(state: dict) -> dict:
    """Drop pretraining and classification heads, and the `model.` prefix that goes with them."""
    return {k.removeprefix("model."): v for k, v in state.items() if not k.startswith(HEAD_PREFIXES)}


def load_state(folder: Path) -> dict:
    if (folder / "model.safetensors").exists():
        from safetensors.torch import load_file

        return load_file(folder / "model.safetensors")
    import torch

    return torch.load(folder / "pytorch_model.bin", map_location="cpu", weights_only=True)


def write_body(source: Path, target: Path) -> None:
    from safetensors.torch import save_file

    for file in source.glob("*.json"):
        shutil.copy(file, target / file.name)
    if (source / "1_Pooling").is_dir():
        shutil.copytree(source / "1_Pooling", target / "1_Pooling")
    config = json.loads((source / "config.json").read_text(encoding="utf-8"))
    config["architectures"] = ["ModernBertModel"]
    (target / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    state = {k: v.contiguous().clone() for k, v in body_only(load_state(source)).items()}
    save_file(state, target / "model.safetensors", metadata={"format": "pt"})


def missing_keys(gguf_file: Path) -> list[str]:
    sys.path.insert(0, str(LLAMA_CPP / "gguf-py"))
    from gguf import GGUFReader

    fields = GGUFReader(gguf_file).fields
    return [key for key in REQUIRED_KEYS if key not in fields]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--hf", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--outtype", choices=["f32", "f16", "q8_0"], default="f16")
    args = parser.parse_args()

    # The converter names the model after its folder, so keep the original folder name.
    with tempfile.TemporaryDirectory() as tmp:
        body = Path(tmp) / args.hf.name
        body.mkdir()
        write_body(args.hf, body)
        command = [sys.executable, str(LLAMA_CPP / "convert_hf_to_gguf.py"), str(body)]
        command += ["--outtype", args.outtype, "--outfile", str(args.out)]
        subprocess.run(command, check=True)

    if missing := missing_keys(args.out):
        args.out.unlink()
        raise SystemExit(f"{args.out.name} lacks {', '.join(missing)}; removed it")
    print(f"{args.out} {args.out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
