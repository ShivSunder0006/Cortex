import json
import sys
from collections import Counter

import pytest

tokenizers = pytest.importorskip("tokenizers")

from cortex_ml.export.trim_vocab import (  # noqa: E402
    LLAMA_CPP,
    ROUND_TRIPS,
    byte_pieces,
    check_round_trips,
    count_pieces,
    growth,
    is_plain,
    load_kept,
    save_kept,
    select,
    trim_gguf,
    trim_tokenizer,
    with_parents,
)


@pytest.fixture(scope="module")
def original():
    from tokenizers import Tokenizer, decoders, models, pre_tokenizers, processors, trainers

    t = Tokenizer(models.BPE())
    t.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    t.decoder = decoders.ByteLevel()
    texts = ["the kiln is hot and the glaze is blue", "Привет мир, привет дом", "x = {'a': 1}"] * 5
    alphabet = pre_tokenizers.ByteLevel.alphabet()
    trainer = trainers.BpeTrainer(vocab_size=400, special_tokens=["<s>", "</s>"], initial_alphabet=alphabet)
    t.train_from_iterator(texts, trainer)
    t.add_special_tokens(["<late>"])
    t.post_processor = processors.TemplateProcessing(
        single="<s> $A <late>", special_tokens=[("<s>", 0), ("<late>", t.token_to_id("<late>"))]
    )
    return t


def trim(original, texts, plain_below=0):
    spec = json.loads(original.to_str())
    kept = select(spec, count_pieces(original, texts), 1, plain_below)
    return kept, tokenizers.Tokenizer.from_str(json.dumps(trim_tokenizer(spec, kept)))


def test_counted_text_is_split_exactly_as_before(original):
    kept, trimmed = trim(original, ["the glaze is hot"])
    assert len(kept) < original.get_vocab_size()
    for text in ("the glaze is hot", "the hot", "the glaze is hot is hot"):
        assert trimmed.encode(text).tokens == original.encode(text).tokens
    assert growth(original, trimmed, ["the glaze"]) == 0


def test_any_other_text_survives(original):
    _, trimmed = trim(original, ["the glaze is hot"])
    check_round_trips(original, trimmed, ["Привет мир", *ROUND_TRIPS])
    assert growth(original, trimmed, ["Привет мир"]) > 0


def test_special_tokens_keep_their_place(original):
    _, trimmed = trim(original, ["the glaze"])
    assert trimmed.encode("the").tokens == original.encode("the").tokens
    assert trimmed.token_to_id("<late>") == trimmed.get_vocab_size() - 1


def test_every_kept_piece_can_still_be_built(original):
    spec = json.loads(original.to_str())
    _, trimmed = trim(original, ["the kiln is hot and the glaze is blue"])
    kept = json.loads(trimmed.to_str())["model"]
    built = byte_pieces() | {a + b for a, b in kept["merges"]}
    assert kept["vocab"].keys() <= built | {t["content"] for t in spec["added_tokens"]}


def test_parents_are_followed_all_the_way_down():
    merges = [("a", "b"), ("ab", "c"), ("x", "y")]
    assert with_parents({"abc"}, merges) == {"abc", "ab", "c", "a", "b"}


def test_plain_pieces_with_low_numbers_are_kept(original):
    without, _ = trim(original, ["blue"])
    with_plain, _ = trim(original, ["blue"], plain_below=10_000)
    assert set(without) < set(with_plain)
    assert is_plain("\u0120the") and not is_plain("\u00d0\u0141")


def test_rare_pieces_are_dropped(original):
    spec = json.loads(original.to_str())
    counts = Counter({original.token_to_id("\u0120glaze") or original.encode(" glaze").ids[-1]: 1})
    assert len(select(spec, counts, 2, 0)) < len(select(spec, counts, 1, 0))


@pytest.mark.skipif(not (LLAMA_CPP / "gguf-py").exists(), reason="needs the llama.cpp submodule")
def test_model_file_keeps_only_the_chosen_rows(tmp_path):
    np = pytest.importorskip("numpy")
    sys.path.insert(0, str(LLAMA_CPP / "gguf-py"))
    import gguf

    source, tokens = tmp_path / "model.gguf", ["a", "b", "ab", "c", "<end>"]
    table = np.random.default_rng(0).normal(size=(5, 64)).astype(np.float32)
    layer = np.arange(128, dtype=np.float32).reshape(2, 64)
    writer = gguf.GGUFWriter(source, "llama")
    writer.add_uint32("llama.vocab_size", 5)
    writer.add_token_list(tokens)
    writer.add_token_types([1, 1, 1, 1, 3])
    writer.add_token_merges(["a b", "c c"])
    writer.add_eos_token_id(4)
    writer.add_string("tokenizer.chat_template", "{{ messages }}")
    writer.add_tensor("token_embd.weight", table)
    writer.add_tensor("blk.0.weight", layer)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()

    for table_type in (None, "Q4_0"):
        target = tmp_path / f"{table_type}.gguf"
        trim_gguf(source, target, [0, 1, 2, 4], table_type)
        reader = gguf.GGUFReader(target)
        value = {name: field.contents() for name, field in reader.fields.items()}
        assert value["tokenizer.ggml.tokens"] == ["a", "b", "ab", "<end>"]
        assert value["tokenizer.ggml.token_type"] == [1, 1, 1, 3]
        assert value["tokenizer.ggml.merges"] == ["a b"]
        assert value["tokenizer.ggml.eos_token_id"] == 3
        assert value["llama.vocab_size"] == 4
        assert value["tokenizer.chat_template"] == "{{ messages }}"
        tensors = {t.name: t for t in reader.tensors}
        assert np.array_equal(tensors["blk.0.weight"].data, layer)
        rows = gguf.quants.dequantize(
            tensors["token_embd.weight"].data, tensors["token_embd.weight"].tensor_type
        )
        # Four bits give 16 steps over the range of each block of 32 values.
        allowed = 0 if table_type is None else np.abs(table).max() / 8
        assert rows.shape == (4, 64) and np.abs(rows - table[[0, 1, 2, 4]]).max() <= allowed


@pytest.mark.parametrize("kept", [[0], [0, 1, 2, 3], [0, 2, 3, 9, 10, 11, 40], [5, 7, 9]])
def test_chosen_pieces_survive_saving(tmp_path, kept):
    save_kept(tmp_path / "vocab.txt", kept)
    assert load_kept(tmp_path / "vocab.txt") == kept
