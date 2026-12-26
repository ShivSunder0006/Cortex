"""Averages the weights of a trained model with those of the model it started from.

A share of 0 is the stock model, 1 is the trained one. This often keeps most of what was learned and brings
back some of the general knowledge that training pushed out.
"""

from __future__ import annotations

import shutil
from pathlib import Path


def blend(stock: Path, trained: Path, share: float, out: Path) -> Path:
    """Writes a model folder that `Embedder` can load. Both models need the same layers."""
    import torch
    from transformers import AutoModel

    if not 0 <= share <= 1:
        raise ValueError(f"share must be between 0 and 1, not {share}")
    model = AutoModel.from_pretrained(stock, dtype=torch.float32)
    old = model.state_dict()
    new = AutoModel.from_pretrained(trained, dtype=torch.float32).state_dict()
    if {k: v.shape for k, v in old.items()} != {k: v.shape for k, v in new.items()}:
        raise ValueError("the two models do not have the same layers")
    mixed = {k: torch.lerp(v, new[k], share) if v.is_floating_point() else v for k, v in old.items()}
    model.load_state_dict(mixed)
    model.save_pretrained(out)
    for file in ("tokenizer.json", "tokenizer_config.json"):
        shutil.copyfile(trained / file, out / file)
    return out
