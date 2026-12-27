import json
from collections import Counter

import pytest

tokenizers = pytest.importorskip("tokenizers")
pytest.importorskip("yaml")

from cortex_ml.data.retrieval_sets import RetrievalSet  # noqa: E402
from cortex_ml.evaluate.search_files import sample_documents  # noqa: E402
from cortex_ml.export.trim_search import select_common, shares  # noqa: E402
from cortex_ml.export.trim_vocab import check_round_trips, trim_tokenizer  # noqa: E402
from tests.test_trim_vocab import original  # noqa: E402, F401


def test_groups_have_the_same_say():
    share = shares([Counter({1: 900, 2: 100}), Counter({2: 1})])
    assert share == pytest.approx({1: 0.45, 2: 0.55})


def test_common_pieces_stay_and_the_limit_holds(original):  # noqa: F811
    spec = json.loads(original.to_str())
    ids = original.encode("the glaze", add_special_tokens=False).ids
    limit = 256 + 3 + 12
    kept = select_common(spec, shares([Counter(ids)]), limit)
    assert len(kept) <= limit
    trimmed = tokenizers.Tokenizer.from_str(json.dumps(trim_tokenizer(spec, kept)))
    assert trimmed.encode("the glaze").tokens == original.encode("the glaze").tokens
    check_round_trips(original, trimmed, ["Привет, the kiln"])
    with pytest.raises(ValueError):
        select_common(spec, {}, 100)


def test_a_sample_keeps_every_right_document():
    documents = {str(i): None for i in range(50)}
    data = RetrievalSet("x", documents, {"q": "?"}, {"q": {"7": 1}})
    small = sample_documents(data, 10, 1)
    assert len(small.documents) == 11 and "7" in small.documents
    assert list(small.documents) == sorted(small.documents, key=int)
    assert small.documents == sample_documents(data, 10, 1).documents
