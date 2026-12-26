"""Learning from a teacher: its vectors, the loss, and one small training on the CPU."""

import json

import numpy as np
import pytest

from cortex_ml.train.teacher_vectors import main_axes, question_rows, shorten, training_texts


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_rows_point_at_the_right_texts(tmp_path):
    passages = write(tmp_path / "p.jsonl", [{"title": "T", "text": "a"}, {"title": "", "text": "b"}])
    pairs = write(tmp_path / "q.jsonl", [{"question": q} for q in ("one", "two", "one", "three")])
    texts = training_texts(pairs, passages)
    assert texts == ["T\na", "b", "one", "two", "three"]
    assert all(texts[row] == q for q, row in question_rows(pairs, 2).items())


def test_shortening_keeps_angles_when_the_rest_is_empty():
    rng = np.random.default_rng(1)
    turn = np.linalg.qr(rng.normal(size=(12, 12)))[0]
    vectors = (rng.normal(size=(200, 5)) @ turn[:5]).astype(np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    axes, kept = main_axes(vectors, 5)
    short = shorten(vectors, axes)
    assert short.shape == (200, 5) and kept == pytest.approx(1)
    assert np.allclose(short @ short.T, vectors @ vectors.T, atol=1e-5)
    assert main_axes(vectors, 3)[1] < 0.95


@pytest.fixture
def loss_for():
    torch = pytest.importorskip("torch")
    pytest.importorskip("sentence_transformers", reason="needs kaggle/requirements-train.txt")
    from cortex_ml.train.distill import DistillLoss

    teacher = torch.nn.functional.normalize(torch.randn(30, 8, generator=torch.manual_seed(3)), dim=-1)
    labels = torch.arange(30).reshape(10, 3)

    def run(texts, **weights):
        """Loss and gradients for vectors given in two pieces, as the trainer does with its small batches."""
        reps = [[t[:4].clone().requires_grad_(), t[4:].clone().requires_grad_()] for t in texts]
        loss = DistillLoss(torch.nn.Sequential(torch.nn.Identity()), teacher, weights, mini_batch_size=4)
        value = loss.calculate_loss(reps, labels, with_backward=True)
        return value.item(), [torch.cat([p.grad for p in r]) for r in reps]

    return run, [teacher[labels[:, i]] for i in range(3)], torch


def test_a_perfect_copy_costs_nothing(loss_for):
    run, same, _ = loss_for
    for goal in ("copy", "rank"):
        value, gradients = run(same, **{goal: 1})
        assert value == pytest.approx(0, abs=1e-5), goal
        assert max(g.abs().max() for g in gradients) < 1e-4, goal


def test_rank_looks_only_at_the_order_and_copy_at_the_vectors(loss_for):
    run, same, torch = loss_for
    turned = (torch.cat(same) @ torch.linalg.qr(torch.randn(8, 8))[0]).split(10)
    assert run(turned, rank=1)[0] == pytest.approx(0, abs=1e-5)
    assert run(turned, copy=1)[0] > 0.3


def test_goals_add_up_with_their_gradients(loss_for):
    run, _, torch = loss_for
    texts = [torch.randn(10, 8) for _ in range(3)]
    copy, rank, contrast = (run(texts, **{g: 1}) for g in ("copy", "rank", "contrast"))
    value, gradients = run(texts, copy=2, rank=0.5, contrast=1)
    assert value == pytest.approx(2 * copy[0] + 0.5 * rank[0] + contrast[0], rel=1e-4)
    for i, g in enumerate(gradients):
        assert torch.allclose(g, 2 * copy[1][i] + 0.5 * rank[1][i] + contrast[1][i], atol=1e-5)


def test_unknown_goals_are_refused(loss_for):
    run, same, _ = loss_for
    with pytest.raises(ValueError):
        run(same, copi=1)
