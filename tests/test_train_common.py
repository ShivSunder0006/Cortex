import json
import time

from cortex_ml.train.common import Budget, latest_checkpoint, mark_complete


def test_newest_complete_checkpoint_wins(tmp_path):
    for step in (9, 100, 20):
        (tmp_path / f"step-{step}").mkdir()
        mark_complete(tmp_path / f"step-{step}", {"step": step})
    assert latest_checkpoint(tmp_path).name == "step-100"


def test_interrupted_save_is_skipped(tmp_path):
    (tmp_path / "step-1").mkdir()
    mark_complete(tmp_path / "step-1", {"step": 1})
    (tmp_path / "step-2").mkdir()  # the session died while this one was being written
    assert latest_checkpoint(tmp_path).name == "step-1"
    assert json.loads((tmp_path / "step-1" / "complete.json").read_text()) == {"step": 1}


def test_no_checkpoint(tmp_path):
    assert latest_checkpoint(tmp_path / "missing") is None


def test_budget():
    assert not Budget(minutes=1).spent
    assert Budget(minutes=1, started=time.monotonic() - 61).spent
