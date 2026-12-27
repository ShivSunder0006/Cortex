"""Needs the packages in kaggle/requirements-train.txt and the Ettin files, so it runs in .venv-train-cpu."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")

from cortex_ml.generation.spans import Window  # noqa: E402
from cortex_ml.train.answerer import batches, loss_of, target, teacher_loss  # noqa: E402

HERE = Path(__file__).parents[1]


def test_target_is_the_part_with_the_whole_answer():
    parts = [Window([0] * 6, 2, [(0, 3), (4, 7), (8, 11)]), Window([0] * 6, 2, [(4, 7), (8, 11), (12, 15)])]
    assert target(parts, 8, 15) == (parts[1], 3, 4)
    assert target(parts, 4, 6) is None or target(parts, 4, 7)[1:] == (3, 3)
    assert target(parts, 20, 22) is None


def test_batches_repeat_with_the_same_seed():
    sizes = [i % 17 for i in range(400)]
    assert batches(sizes, 8, 1) == batches(sizes, 8, 1) != batches(sizes, 8, 2)
    assert sorted(i for b in batches(sizes, 8, 1) for i in b) == list(range(400))


def test_marks_inside_the_question_do_not_change_the_loss():
    part = Window([1, 5, 2, 7, 8, 2], 3, [(0, 1), (2, 3)])
    x = torch.zeros(1, 6, 2)
    before = loss_of(x, [part], [3], [4])
    x[0, 1] = 50
    assert torch.equal(before, loss_of(x, [part], [3], [4]))


def test_teacher_loss_is_zero_for_the_same_marks():
    part = Window([1, 5, 2, 7, 8, 2], 3, [(0, 1), (2, 3)])
    x = torch.randn(1, 6, 2)
    assert teacher_loss(x, x, [part], 2.0).item() == pytest.approx(0, abs=1e-5)
    assert teacher_loss(x, x + torch.arange(6).view(1, 6, 1), [part], 2.0).item() > 0


@pytest.mark.skipif(not (HERE / "models/hf/ettin-encoder-17m").exists(), reason="needs the Ettin files")
def test_trains_continues_and_scores(tmp_path):
    kinds = [("answer", ["420 euros"], 15), ("other", [], -1)]
    rows = [
        {"id": str(i), "question": f"What does roof {i} cost?", "title": "Shed", "kind": k, "answers": a,
         "text": "The roof costs 420 euros in total." if a else "The dog sleeps.", "start": s}
        for i in range(24) for k, a, s in [kinds[i % 2]]
    ]  # fmt: skip
    for name in ("train", "held", "validation"):
        (tmp_path / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    config = yaml.safe_load((HERE / "configs/train_answer.yaml").read_text(encoding="utf-8"))
    shape = {"hidden_size": 32, "intermediate_size": 32, "num_attention_heads": 2}
    config |= {"data": str(tmp_path), "output": str(tmp_path / "out"), "batch": 4, "probe_steps": 2,
               "save_every": 4, "log_every": 2, "tiny_random_model": shape}  # fmt: skip
    file = tmp_path / "c.yaml"
    file.write_text(yaml.safe_dump(config), encoding="utf-8")
    run = [sys.executable, "-m", "cortex_ml.train.answerer", "--config", str(file), "--model", "answer-17m"]
    run += ["--lr", "1e-3"]
    first = subprocess.run(run, cwd=HERE, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    folder = tmp_path / "out/answer-17m-lr0.001"
    whole = torch.load(folder / "checkpoints/step-8/state.pt", weights_only=True)
    report = json.loads((folder / "train_report.json").read_text())
    assert report["steps"] == 12 and len(report["losses"]) == 6
    # Without the finished report it goes on from the last save and ends with the same losses.
    (folder / "train_report.json").unlink()
    again = subprocess.run(run, cwd=HERE, capture_output=True, text=True)
    assert "goes on from step 8" in again.stdout, again.stderr
    second = json.loads((folder / "train_report.json").read_text())
    assert second["losses"] == pytest.approx(report["losses"], abs=1e-4) and whole["step"] == 8
    held = [sys.executable, "-m", "cortex_ml.evaluate.short_answers", "held", "--config", str(file)]
    done = subprocess.run([*held, "--run", folder.name], cwd=HERE, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert 0 <= json.loads((folder / "held.json").read_text())["f1"]["all"] <= 1
    # A second training reads two files and learns from the first model.
    config |= {
        "trainings": {"taught": {"model": "answer-17m", "lr": 1e-3, "epochs": 1, "teacher": folder.name}},
        "files": {"train.jsonl": 1, "held.jsonl": 2}, "teacher_share": 0.5, "temperature": 2.0,
    }  # fmt: skip
    file.write_text(yaml.safe_dump(config), encoding="utf-8")
    run = [sys.executable, "-m", "cortex_ml.train.answerer", "--config", str(file), "--training", "taught"]
    done = subprocess.run(run, cwd=HERE, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert json.loads((tmp_path / "out/taught/train_report.json").read_text())["rows"] == 72
