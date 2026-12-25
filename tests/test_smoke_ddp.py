"""Runs the real training script on the CPU with a tiny random model, including a resume."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytest.importorskip("torch", reason="needs `uv sync --extra train`")
TOKENIZER = Path("models/hf/ettin-encoder-17m")


@pytest.mark.skipif(not TOKENIZER.exists(), reason="needs the Ettin-17M download")
def test_trains_saves_and_resumes(tmp_path):
    config = yaml.safe_load(Path("configs/smoke_ddp.yaml").read_text(encoding="utf-8"))
    config |= {
        "model": str(TOKENIZER), "tiny_random_model": True, "batch_per_gpu": 4, "max_tokens": 32,
        "save_every": 6, "max_steps": 8, "output": str(tmp_path / "run"),
    }  # fmt: skip

    def run(steps: int) -> dict:
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(config | {"max_steps": steps}), encoding="utf-8")
        subprocess.run(
            [sys.executable, "-m", "cortex_ml.train.smoke_ddp", str(path)], check=True, timeout=120
        )
        return json.loads((tmp_path / "run" / "report.json").read_text(encoding="utf-8"))

    first = run(8)
    assert (first["resumed_from"], first["final_step"]) == (0, 8)
    second = run(12)
    assert (second["resumed_from"], second["final_step"]) == (8, 12)
