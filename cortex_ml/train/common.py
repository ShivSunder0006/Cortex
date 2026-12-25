"""Pieces shared by every training run: time budget, checkpoints that survive a lost session, reports."""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path


@dataclass
class Budget:
    """Stops a run cleanly before its GPU allowance or the notebook session runs out."""

    minutes: float
    started: float = field(default_factory=time.monotonic)

    @property
    def used(self) -> float:
        return (time.monotonic() - self.started) / 60

    @property
    def spent(self) -> bool:
        return self.used >= self.minutes


def git_commit() -> str:
    run = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    return run.stdout.strip() or "unknown"


def latest_checkpoint(folder: Path, prefix: str = "step") -> Path | None:
    """The newest complete checkpoint. An interrupted save has no marker and is skipped."""
    done = [p for p in folder.glob(f"{prefix}-*") if (p / "complete.json").exists()]
    return max(done, key=lambda p: int(p.name.split("-")[1]), default=None)


def mark_complete(checkpoint: Path, state: dict) -> None:
    (checkpoint / "complete.json").write_text(json.dumps(state), encoding="utf-8")


class HubMirror:
    """Copies checkpoints to a private Hugging Face repository, so a new session can continue.

    Does nothing without a repository name. The token comes from HF_TOKEN and is never printed.
    `run` is a folder in the repository, so that several runs can share it.
    """

    def __init__(self, repo: str | None, run: str = ""):
        self.repo = repo
        self.inside = f"{run}/" if run else ""
        if repo:
            if not os.environ.get("HF_TOKEN"):
                raise SystemExit("HF_TOKEN is not set, but the config asks for checkpoints on the Hub")
            from huggingface_hub import HfApi

            self.api = HfApi()
            self.api.create_repo(repo, private=True, exist_ok=True)

    def upload(self, checkpoint: Path) -> None:
        if self.repo:
            self.api.upload_folder(
                repo_id=self.repo, folder_path=checkpoint, path_in_repo=f"{self.inside}{checkpoint.name}",
                commit_message=f"Checkpoint {checkpoint.name}",
            )  # fmt: skip

    def restore(self, folder: Path) -> None:
        if not self.repo:
            return
        names = [f.removeprefix(self.inside) for f in self.api.list_repo_files(self.repo)
                 if f.startswith(self.inside) and f.endswith("/complete.json")]  # fmt: skip
        steps = {name.split("/")[0] for name in names if name.count("/") == 1}
        if steps:
            newest = max(steps, key=lambda s: int(s.split("-")[1]))
            wanted = [f"{self.inside}{newest}/*"]
            # Files arrive under the same path as in the repository, so `folder` has to end with `run`.
            root = folder.parents[self.inside.count("/") - 1] if self.inside else folder
            self.api.snapshot_download(self.repo, allow_patterns=wanted, local_dir=root)


def write_report(path: Path, config: dict, **facts: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "config": config,
        **facts,
    }
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
