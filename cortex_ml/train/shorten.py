"""Makes a smaller search model by keeping only some layers of a larger one.

    python -m cortex_ml.train.shorten --model models/hf/granite-embedding-small --layers 0 1 2 9 --out runs/x

The result needs training: its layers now get input they have never seen.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from itertools import combinations, pairwise
from pathlib import Path

LAYER = re.compile(r"^((?:model\.)?layers\.)(\d+)(\..+)$")


def allowed(layers: list[int], total: int, rhythm: int) -> bool:
    """Every `rhythm`-th layer reads the whole text, the others only nearby words. llama.cpp works that out
    from the position, so each kept layer needs a new position of the same kind. The first layer is built
    differently and stays.
    """
    rising = all(a < b for a, b in pairwise(layers))
    same_kind = all(old % rhythm == new % rhythm for new, old in enumerate(layers))
    return bool(layers) and layers[0] == 0 and rising and layers[-1] < total and same_kind


def choices(count: int, total: int, rhythm: int) -> list[list[int]]:
    return [list(c) for c in combinations(range(total), count) if allowed(list(c), total, rhythm)]


def shorten_model(source: Path, layers: list[int], out: Path) -> Path:
    from safetensors.torch import load_file, save_file

    config = json.loads((source / "config.json").read_text(encoding="utf-8"))
    total, rhythm = config["num_hidden_layers"], config["global_attn_every_n_layers"]
    if not allowed(layers, total, rhythm):
        raise ValueError(f"layers {layers} do not keep the rhythm of {rhythm} in {total} layers")
    state = {}
    for name, tensor in load_file(source / "model.safetensors").items():
        if found := LAYER.match(name):
            old = int(found[2])
            if old not in layers:
                continue
            name = f"{found[1]}{layers.index(old)}{found[3]}"
        state[name] = tensor
    config["num_hidden_layers"] = len(layers)
    config.pop("layer_types", None)  # newer versions write this list, and it would still have the old length
    out.mkdir(parents=True, exist_ok=True)
    for file in ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json"):
        if (source / file).exists():
            shutil.copyfile(source / file, out / file)
    (out / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    save_file(state, out / "model.safetensors", metadata={"format": "pt"})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--layers", type=int, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    shorten_model(args.model, args.layers, args.out)
    print(f"{args.out}: layers {args.layers}")


if __name__ == "__main__":
    main()
