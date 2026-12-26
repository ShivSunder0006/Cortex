from cortex_ml.evaluate.choose_embedder import BENCH, choose
from cortex_ml.retrieval.fusion import fuse


def row(bench, public, loss=0.0):
    return {BENCH: {"ndcg@10": bench, "gain": {"mean": 0}}, "p": {"ndcg@10": public, "gain": {"mean": -loss}}}


def test_public_sets_decide_between_equal_scores():
    results = {"a": row(0.750, 0.40), "b": row(0.745, 0.42), "c": row(0.70, 0.50), "d": row(0.80, 0.60, 0.02)}
    assert choose(results, max_loss=0.01, close=0.01) == "b"
    assert choose({"d": results["d"]}, 0.01, 0.01) is None


def test_weights_move_a_ranking_forward():
    keywords, vectors = ["a", "b"], ["b", "a"]
    assert fuse([keywords, vectors], 2, weights=(0.5, 1)) == ["b", "a"]
    assert fuse([keywords, vectors], 2, weights=(1, 0.5)) == ["a", "b"]
    assert fuse([keywords, vectors], 2) == fuse([keywords, vectors], 2, weights=(1, 1))
