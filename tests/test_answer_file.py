import sys

import numpy as np
import pytest

from cortex_ml.evaluate.answer_file import cosines, token_vectors
from cortex_ml.export.encoder_to_gguf import LLAMA_CPP
from cortex_ml.export.share_words import share_words
from cortex_ml.generation.spans import Window
from scripts.bench_device import tables
from scripts.bench_firebase import make_plan


class FakeServer:
    def __init__(self, extra=0):
        self.extra = extra

    def post(self, path, content):
        return [{"index": 0, "embedding": [[i, 1.0] for i in content + [0] * self.extra]}]


def test_vectors_keep_the_order_and_size_of_the_parts():
    parts = [Window([1, 5, 2], 1, [(0, 1)]), Window([1, 7], 1, [])]
    first, second = token_vectors(FakeServer(), parts)
    assert first.tolist() == [[1, 1], [5, 1], [2, 1]] and second.tolist() == [[1, 1], [7, 1]]
    with pytest.raises(ValueError, match="4 vectors for 3 pieces"):
        list(token_vectors(FakeServer(extra=1), parts))


def test_cosine_of_each_piece():
    a = np.array([[1.0, 0.0], [1.0, 1.0]])
    assert cosines(a, np.array([[3.0, 0.0], [1.0, -1.0]])).tolist() == [1.0, 0.0]


def test_encoder_cases_run_only_with_their_model():
    case = {"name": "question", "mode": "encode", "tokens": 24, "pooling": "CLS", "models": ["a"]}
    config = {"runs": 2, "models": {"a": {"file": "a.gguf"}, "b": {"file": "b.gguf"}}, "cases": [case]}
    (planned,) = make_plan(config, None, None, [4], 60)["cases"]
    assert planned["id"] == "a__question__t4"
    assert planned["extras"]["mode"] == "encode" and planned["extras"]["tokens"] == 24


def test_encoder_results_get_their_own_table():
    result = {
        "mode": "encode", "name": "a", "case": "question", "tokens": 24, "threads": 4, "model_bytes": 11.2e6,
        "load_ms": 50, "first_ms": 12, "runs": [{"encode_ms": 9}, {"encode_ms": 10}, {"encode_ms": 30}],
        "memory_end": {"peak_rss_mb": 90, "rss_anon_mb": 20}, "thermal_before": 0, "thermal_after": 0,
    }  # fmt: skip
    text = tables([result])
    assert "| a | 24 | 4 | 11.2 | 50 | 12 | 10 | 30 | 90 | 20 | 0→0 |" in text and "Prompt tok/s" not in text


def small_gguf(gguf, file, pieces):
    writer = gguf.GGUFWriter(file, arch="modern-bert")
    writer.add_vocab_size(len(pieces))
    writer.add_tokenizer_model("gpt2")
    writer.add_token_list(pieces)
    writer.add_tensor("token_embd.weight", np.arange(len(pieces) * 4, dtype=np.float32).reshape(-1, 4))
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()


@pytest.mark.skipif(not (LLAMA_CPP / "gguf-py").exists(), reason="needs the llama.cpp submodule")
def test_the_word_list_is_dropped_only_if_the_other_file_has_the_same(tmp_path):
    sys.path.insert(0, str(LLAMA_CPP / "gguf-py"))
    import gguf

    small_gguf(gguf, tmp_path / "search", ["a", "b", "c"])
    small_gguf(gguf, tmp_path / "answer", ["a", "b", "c"])
    small_gguf(gguf, tmp_path / "other", ["a", "c", "b"])
    share_words(tmp_path / "search", tmp_path / "answer", tmp_path / "out")
    out = gguf.GGUFReader(tmp_path / "out")
    assert [n for n in out.fields if n.startswith("tokenizer.")] == ["tokenizer.ggml.model"]
    assert out.fields["tokenizer.ggml.model"].contents() == "no_vocab"
    assert out.fields["modern-bert.vocab_size"].contents() == 3
    assert out.tensors[0].data.tolist() == gguf.GGUFReader(tmp_path / "answer").tensors[0].data.tolist()
    with pytest.raises(ValueError, match="different word lists"):
        share_words(tmp_path / "search", tmp_path / "other", tmp_path / "bad")
