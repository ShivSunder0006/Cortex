from cortex_ml.export.encoder_to_gguf import body_only


def test_heads_are_dropped_and_the_body_is_renamed():
    state = {
        "model.embeddings.tok_embeddings.weight": 1,
        "model.layers.0.attn.Wqkv.weight": 2,
        "model.final_norm.weight": 3,
        "head.dense.weight": 4,
        "decoder.weight": 5,
        "decoder.bias": 6,
        "classifier.weight": 7,
    }
    assert body_only(state) == {
        "embeddings.tok_embeddings.weight": 1,
        "layers.0.attn.Wqkv.weight": 2,
        "final_norm.weight": 3,
    }


def test_a_body_without_the_prefix_is_kept_as_is():
    state = {"embeddings.tok_embeddings.weight": 1, "final_norm.weight": 2}
    assert body_only(state) == state
