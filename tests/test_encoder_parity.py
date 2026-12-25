from pathlib import Path

import numpy as np
import pytest

from cortex_ml.export.encoder_parity import compare, sample_texts, shorten


def test_samples_are_repeatable_and_complete(tmp_path: Path):
    source = tmp_path / "a.md"
    source.write_text(" ".join(f"word{i}" for i in range(2000)), encoding="utf-8")
    first = sample_texts([source], 200)
    assert len(first) == 200
    assert first == sample_texts([source], 200)
    assert all(first)


def test_one_wrong_token_vector_fails_the_check():
    good = np.eye(3, 4, dtype=np.float32)
    bad = good.copy()
    bad[1] = [1, 0, 0, 0]
    expected = [([1, 2, 3], good.flatten())]
    assert compare(expected, [{"tokens": [1, 2, 3], "vector": good.flatten()}], ["t"], "NONE")["passed"]
    report = compare(expected, [{"tokens": [1, 2, 3], "vector": bad.flatten()}], ["t"], "NONE")
    assert not report["passed"]
    assert (report["vectors"], report["vectors_below_threshold"]) == (3, 1)


def test_token_mismatch_fails_even_with_equal_vectors():
    v = np.ones(4, dtype=np.float32)
    report = compare([([1, 2], v)], [{"tokens": [1, 3], "vector": v}], ["t"], "CLS")
    assert report["token_mismatches"] == 1
    assert not report["passed"]


def test_long_texts_are_shortened_to_fit():
    def count(text):
        return len(text.split(" "))

    assert shorten("a b c", count, 3) == "a b c"
    assert count(shorten("word " * 100, count, 30)) <= 30
    with pytest.raises(ValueError, match="single word"):
        shorten("x", lambda _: 99, 30)
