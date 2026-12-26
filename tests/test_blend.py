import pytest

from cortex_ml.train.blend import blend

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")


def save(folder, seed, hidden=16):
    torch.manual_seed(seed)
    config = transformers.BertConfig(
        vocab_size=20, hidden_size=hidden, num_hidden_layers=1, num_attention_heads=2, intermediate_size=16
    )
    model = transformers.BertModel(config)
    model.save_pretrained(folder)
    for file in ("tokenizer.json", "tokenizer_config.json"):
        (folder / file).write_text(str(seed), encoding="utf-8")
    return model.state_dict()


def test_weights_lie_between_the_two_models(tmp_path):
    old, new = save(tmp_path / "old", 1), save(tmp_path / "new", 2)
    out = blend(tmp_path / "old", tmp_path / "new", 0.25, tmp_path / "out")
    mixed = transformers.AutoModel.from_pretrained(out).state_dict()
    assert mixed.keys() == old.keys()
    for name, value in mixed.items():
        if value.is_floating_point():
            torch.testing.assert_close(value, 0.75 * old[name] + 0.25 * new[name])
    assert (out / "tokenizer.json").read_text(encoding="utf-8") == "2"


def test_different_models_and_wrong_shares_are_refused(tmp_path):
    save(tmp_path / "old", 1)
    save(tmp_path / "new", 2, hidden=32)
    with pytest.raises(ValueError, match="same layers"):
        blend(tmp_path / "old", tmp_path / "new", 0.5, tmp_path / "out")
    with pytest.raises(ValueError, match="between 0 and 1"):
        blend(tmp_path / "old", tmp_path / "new", 1.5, tmp_path / "out")
