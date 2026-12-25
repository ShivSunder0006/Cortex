"""Downloads from Hugging Face, always at an exact commit so results can be repeated."""

from __future__ import annotations

import re
from pathlib import Path

DATA = Path("data/hub")
MODELS = Path("models/hf")


def dataset_file(repo: str, commit: str, file: str) -> Path:
    from huggingface_hub import hf_hub_download

    _require_commit(commit)
    folder = DATA / repo.replace("/", "--") / commit[:12]
    return Path(hf_hub_download(repo, file, repo_type="dataset", revision=commit, local_dir=folder))


def tokenizer_file(name: str, repo: str, commit: str) -> Path:
    from huggingface_hub import hf_hub_download

    _require_commit(commit)
    folder = MODELS.parent / "tokenizers" / name
    return Path(hf_hub_download(repo, "tokenizer.json", revision=commit, local_dir=folder))


def model_folder(name: str, repo: str, commit: str) -> Path:
    from huggingface_hub import snapshot_download

    _require_commit(commit)
    weights = ["model.safetensors", "pytorch_model.bin"]
    from huggingface_hub import HfApi

    files = HfApi().list_repo_files(repo, revision=commit)
    chosen = next(w for w in weights if w in files)
    wanted = ["*.json", "*.txt", "1_Pooling/*", "README.md", chosen]
    return Path(snapshot_download(repo, revision=commit, allow_patterns=wanted, local_dir=MODELS / name))


def _require_commit(commit: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError(f"{commit!r} is not a full commit ID. Branch names can change over time.")
