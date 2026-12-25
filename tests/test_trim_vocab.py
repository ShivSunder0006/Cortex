import json
from collections import Counter

import pytest

tokenizers = pytest.importorskip("tokenizers")

from cortex_ml.export.trim_vocab import (  # noqa: E402
    ROUND_TRIPS,
    byte_pieces,
    check_round_trips,
    count_pieces,
    growth,
    is_plain,
    select,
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
