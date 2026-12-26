from cortex_ml.data.retrieval_sets import Document, RetrievalSet
from cortex_ml.evaluate.choose_blend import choose, keep_documents, sample_questions


def small_set():
    return RetrievalSet(
        "x",
        {n: Document("", n) for n in "abcdef"},
        {q: q for q in ("1", "2", "3")},
        {"1": {"f": 1}, "2": {"b": 1}, "3": {"c": 1}},
    )


def test_right_documents_and_first_rivals_are_kept():
    data = keep_documents(small_set(), [{"1": ["a", "d"]}, {"1": ["e", "d"]}], rivals=1)
    assert list(data.documents) == ["a", "b", "c", "e", "f"]


def test_sample_is_repeatable_and_consistent():
    one, two = (sample_questions(small_set(), 2, 5) for _ in range(2))
    assert one == two
    assert len(one.questions) == 2 and one.questions.keys() == one.qrels.keys()


def test_best_on_bench_wins_only_if_public_loss_is_small():
    def row(bench, loss):
        return {"b": {"ndcg@10": bench, "gain": {"mean": 0}}, "p": {"ndcg@10": 0, "gain": {"mean": -loss}}}

    results = {"0.25": row(0.70, 0.0), "0.5": row(0.72, 0.01), "0.75": row(0.74, 0.02)}
    assert choose(results, "b", 0.01) == "0.5"
    assert choose({"0.75": results["0.75"]}, "b", 0.01) is None
