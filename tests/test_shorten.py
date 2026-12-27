import json

import pytest

from cortex_ml.train.shorten import allowed, choices, shorten_model


def test_kept_layers_keep_their_kind():
    assert allowed([0, 1, 2, 9], 12, 3)
    assert not allowed(
        [0, 2, 5], 12, 3
    )  # a layer that reads nearby words only is still one, but not in rhythm
    assert not allowed([3, 4, 5], 12, 3) and not allowed([0, 1, 2, 12], 12, 3) and not allowed([], 12, 3)
    assert all(c[0] == 0 and [i % 3 for i in c] == [0, 1, 2, 0] for c in choices(4, 12, 3))
    assert len(choices(12, 12, 3)) == 1


def test_a_shortened_model_runs_the_kept_layers(tmp_path):
    torch = pytest.importorskip("torch")
    from transformers import AutoModel, ModernBertConfig, ModernBertModel

    torch.manual_seed(1)
    config = ModernBertConfig(
        vocab_size=60, hidden_size=16, intermediate_size=32, num_attention_heads=2, num_hidden_layers=6,
        pad_token_id=0, bos_token_id=1, eos_token_id=2, cls_token_id=1, sep_token_id=2,
        global_attn_every_n_layers=3, local_attention=4,
    )  # fmt: skip
    whole = ModernBertModel(config).eval()
    whole.save_pretrained(tmp_path / "whole")
    saved = json.loads((tmp_path / "whole/config.json").read_text())
    saved["global_attn_every_n_layers"] = 3
    (tmp_path / "whole/config.json").write_text(json.dumps(saved))
    short = AutoModel.from_pretrained(shorten_model(tmp_path / "whole", [0, 1, 5], tmp_path / "short")).eval()
    whole.layers = torch.nn.ModuleList([whole.layers[i] for i in (0, 1, 5)])
    ids = torch.randint(3, 60, (2, 12))
    with torch.no_grad():
        assert torch.allclose(short(ids).last_hidden_state, whole(ids).last_hidden_state, atol=1e-6)
    with pytest.raises(ValueError):
        shorten_model(tmp_path / "whole", [0, 2], tmp_path / "wrong")
