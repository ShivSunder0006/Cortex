"""Runs the search model training on the CPU with a tiny random model: two processes, resume, stop rules."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytest.importorskip("sentence_transformers", reason="needs kaggle/requirements-train.txt")
MODEL = Path("models/hf/ettin-encoder-17m")
pytestmark = pytest.mark.skipif(not MODEL.exists(), reason="needs the Ettin-17M download")


@pytest.fixture
def train(tmp_path):
    words = ["kiln", "glaze", "note", "map", "paper", "soup", "boat", "recipe", "park", "sensor", "a", "b"]
    rows = [
        {
            "question": f"which {words[i % 12]} is number {i}?",
            "title": f"Page {i}",
            "text": f"The {words[i % 12]} has number {i}.",
            "wrong": [{"title": "", "text": f"Nothing about {i}, but about {words[(i + 5) % 12]}."}],
        }
        for i in range(120)
    ]
    pairs = tmp_path / "pairs.jsonl"
    pairs.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    config = yaml.safe_load(Path("configs/train_teacher.yaml").read_text(encoding="utf-8")) | {
        "model": {"path": str(MODEL), "pooling": "MEAN"},
        "tiny_random_model": {
            "hidden_size": 32, "intermediate_size": 64, "num_attention_heads": 2,
        },
        "pairs": str(pairs), "negatives": 1, "batch_per_gpu": 4, "mini_batch": 2, "max_tokens": 32,
        "log_every": 2, "save_every": 4, "probe_steps": 2, "max_minutes": 5, "output": str(tmp_path / "run"),
    }  # fmt: skip

    def run(processes: int = 1, **changes) -> tuple[subprocess.CompletedProcess, dict | None]:
        file = tmp_path / "config.yaml"
        file.write_text(yaml.safe_dump(config | changes), encoding="utf-8")
        launcher = (
            ["-m", "torch.distributed.run", "--nproc_per_node", str(processes)] if processes > 1 else []
        )
        done = subprocess.run(
            [sys.executable, *launcher, "-m", "cortex_ml.train.embedder", str(file)],
            capture_output=True, text=True, timeout=150, encoding="utf-8", errors="replace",
            env={**os.environ, "CUDA_VISIBLE_DEVICES": "-1", "USE_LIBUV": "0"},
        )  # fmt: skip
        report = tmp_path / "run" / "report.json"
        return done, json.loads(report.read_text(encoding="utf-8")) if report.exists() else None

    return run


def test_resumes_and_refuses_other_settings(train):
    done, report = train(max_steps=8)
    assert done.returncode == 0, done.stderr[-2000:]
    assert (report["resumed_from"], report["final_step"], report["finished"]) == (0, 8, True)
    done, report = train(max_steps=12)
    assert (report["resumed_from"], report["final_step"]) == (8, 12), done.stderr[-2000:]
    done, _ = train(max_steps=16, learning_rate=1e-3)
    assert done.returncode and "belongs to other settings" in done.stderr


def test_stops_when_time_will_not_be_enough(train):
    done, report = train(max_steps=1_000_000, max_minutes=1)
    assert done.returncode and "longer than max_minutes" in done.stderr
    assert report is None


def test_stops_on_a_broken_loss(train):
    done, report = train(max_steps=20, learning_rate=1e30)
    assert done.returncode and "Loss became nan" in done.stderr
    assert report is None


def test_two_processes(train):
    done, report = train(processes=2, max_steps=8)
    assert done.returncode == 0, done.stderr[-3000:]
    assert (report["processes"], report["final_step"]) == (2, 8)
