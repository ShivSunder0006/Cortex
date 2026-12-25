import json
import time

from cortex_ml.train.common import Budget, HubMirror, latest_checkpoint, mark_complete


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


class FakeHub:
    def __init__(self, files):
        self.files, self.asked = files, None

    def list_repo_files(self, repo):
        return self.files

    def snapshot_download(self, repo, allow_patterns, local_dir):
        self.asked = (allow_patterns, local_dir)


def test_runs_that_share_a_repository_stay_apart(tmp_path):
    mirror = HubMirror(None, "teacher")
    mirror.repo = "someone/checkpoints"
    mirror.api = FakeHub(
        ["step-900/complete.json", "student/checkpoint-800/complete.json", "teacher/checkpoint-90/x.bin"]
        + [f"teacher/checkpoint-{n}/complete.json" for n in (5, 40)]
    )
    mirror.restore(tmp_path / "teacher")
    assert mirror.api.asked == (["teacher/checkpoint-40/*"], tmp_path)
