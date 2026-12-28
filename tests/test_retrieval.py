import json
import random
import time

import numpy as np
import pytest

from cortex_ml.data.retrieval_sets import load_bench
from cortex_ml.evaluate.retrieval_baselines import document_run, keyword_run, passages, summarize, table
from cortex_ml.retrieval.dense import quantize, vector_search
from cortex_ml.retrieval.fusion import fuse, is_devanagari, join
from cortex_ml.retrieval.keyword import KeywordIndex, fts_query
from cortex_ml.retrieval.text import Chunk, chunk, clean, embedding_text


def count(text: str) -> int:
    return len(text.split())


def test_clean_joins_accents_and_tidies_space():
    assert clean("cafe\u0301\u00a0 bar\r\nline\u00ad two  \n\n\n\nend\n") == "café bar\nline two\n\nend"


def test_clean_keeps_code_indentation():
    assert clean("def f():\n\treturn  1") == "def f():\n    return 1"


def test_clean_is_stable():
    text = "a\t b\r\n\r\n\r\n  c\u200b d "
    assert clean(clean(text)) == clean(text)


def make_document(rng: random.Random) -> str:
    parts = []
    for _ in range(rng.randint(1, 12)):
        kind = rng.choice(["text", "text", "text", "heading", "list", "code", "long"])
        sentence = lambda: " ".join(["Word"] + ["word"] * rng.randint(1, 25)) + "."  # noqa: E731
        if kind == "heading":
            parts.append("## " + sentence()[:-1])
        elif kind == "list":
            parts.append("\n".join("- " + sentence() for _ in range(rng.randint(1, 5))))
        elif kind == "code":
            parts.append("```\nx = 1\n\n    y = 2\n```")
        elif kind == "long":
            parts.append("word " * rng.randint(60, 300) + "end")
        else:
            parts.append(" ".join(sentence() for _ in range(rng.randint(1, 9))))
    return clean("\n\n".join(parts))


@pytest.mark.parametrize("seed", range(60))
def test_chunks_cover_everything_and_respect_the_limit(seed):
    document = make_document(random.Random(seed))
    chunks = chunk(document, count, max_tokens=50, overlap_tokens=10)
    covered = set()
    for c in chunks:
        assert c.text == document[c.start : c.end]
        assert count(c.text) <= 50
        covered.update(range(c.start, c.end))
    missing = "".join(ch for i, ch in enumerate(document) if i not in covered)
    assert not missing.strip()
    assert [c.start for c in chunks] == sorted({c.start for c in chunks})


def test_sentences_stay_whole_and_overlap():
    document = (
        "Dr. Quill met J. Smith at 3.5 bar. See Fig. 2 for it. They said no. Then it ended! Was it over?"
    )
    starts = [c.text.split()[0] for c in chunk(document, count, max_tokens=8, overlap_tokens=0)]
    assert starts == ["Dr.", "See", "Then"]
    overlapping = chunk(document, count, max_tokens=12, overlap_tokens=5)
    assert overlapping[1].text.startswith("See Fig. 2 for it.") or "They said no." in overlapping[1].text


def test_a_heading_starts_a_new_chunk_when_the_current_one_is_half_full():
    document = "# One\n\n" + "Word word word word. " * 8 + "\n\n# Two\n\nShort text here."
    chunks = chunk(clean(document), count, max_tokens=50)
    assert [c.heading for c in chunks] == ["One", "Two"]
    assert chunks[1].text.startswith("# Two")


def test_text_without_spaces_is_still_split():
    chunks = chunk("x" * 1000, len, max_tokens=300)
    assert "".join(c.text for c in chunks) == "x" * 1000


def test_empty_document():
    assert chunk("", count) == []


def test_one_huge_paragraph_is_fast():
    document = "This is a sentence with seven words. " * 20_000
    started = time.perf_counter()
    chunk(document.strip(), count)
    assert time.perf_counter() - started < 5


def test_title_and_heading_are_added_once():
    inside = Chunk(0, 9, "# Glaze\n\nText", "Glaze")
    later = Chunk(9, 13, "Text", "Glaze")
    assert embedding_text("Kiln log", inside) == "Kiln log\n# Glaze\n\nText"
    assert embedding_text("Kiln log", later) == "Kiln log\nGlaze\nText"
    assert embedding_text("", later) == "Glaze\nText"


def test_query_rules_match_the_app():
    # The same cases as FtsQueryTest.kt.
    assert fts_query("Glaze firing") == '"glaze" OR "firing"'
    assert fts_query('C++ "notes* NEAR(x)') == '"c" OR "notes" OR "near" OR "x"'
    assert fts_query("किताब") == '"किताब"'
    assert fts_query("  ?! ") is None
    assert fts_query("") is None
    assert fts_query(" ".join(f"w{i}" for i in range(100))).count(" OR ") == 31


def test_keyword_search():
    index = KeywordIndex(["a", "b", "c"], ["kiln firing schedule", "sourdough feeding", "the kiln broke"])
    assert index.search("When was the kiln fired?", 10)[0] == "a"
    assert index.search("???", 10) == []


def test_hindi_words_keep_their_vowel_signs():
    index = KeywordIndex(["argument", "delhi"], ["यह दलील है", "यह दिल्ली है"])
    assert index.search("दिल्ली", 10) == ["delhi"]


def test_vector_search_and_quantization():
    assert quantize(np.array([1.0, -1.0, 0.5, 0.0])).tolist() == [127, -127, 64, 0]
    docs = np.array([[1, 0], [0, 1], [0.6, 0.8]], dtype=np.float32)
    assert vector_search(docs[:1], docs, ["x", "y", "z"], 2) == [["x", "z"]]


def test_equal_vectors_keep_their_order():
    rng = np.random.default_rng(3)
    vector = rng.normal(size=16)
    docs = np.repeat(vector[None] / np.linalg.norm(vector), 101, axis=0).astype(np.float32)
    assert vector_search(docs[:1], docs, range(101), 101) == [list(range(101))]


def test_fusion_rewards_agreement():
    assert fuse([["a", "b"], ["b", "c"]], 3) == ["b", "a", "c"]


def test_for_hindi_questions_the_keywords_come_first():
    assert join("दिल्ली कहाँ है?", ["a", "b"], ["c", "b", "d"], 4) == ["a", "b", "c", "d"]
    assert join("Where is it?", ["a", "b"], ["c", "b", "d"], 4)[0] == "b"
    assert is_devanagari("PDF में क्या लिखा है?")
    assert not is_devanagari("What does नमस्ते mean?")
    assert not is_devanagari("42?")


def test_bench_set_is_searched_in_chunks_and_scored_by_document(tmp_path):
    long = " ".join(f"Sentence {i} talks about the garden wall." for i in range(60))
    documents = [
        {"id": "a", "title": "Wall", "text": f"{long} The mortar is lime."},
        {"id": "b", "title": "Roof", "text": "Slate, and nothing else."},
    ]
    questions = [
        {"id": "q1", "text": "Which mortar?", "thread": "t1", "type": "single", "documents": ["a"]},
        {"id": "q2", "text": "Who called?", "thread": "t1", "type": "unanswerable", "documents": []},
    ]
    for name, rows in {"documents": documents, "questions": questions}.items():
        (tmp_path / f"{name}.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8")

    data = load_bench("bench", tmp_path)
    assert data.qrels == {"q1": {"a": 1}}
    searched = passages(data, lambda text: len(text.split()))
    assert searched.owners.count("a") > 1 and searched.owners[-1] == "b"
    assert all(text.startswith(("Wall\n", "Roof\n")) for text in searched.texts)
    run = document_run(keyword_run(data, searched), searched)
    assert run == {"q1": ["a"]}
    results = summarize({"bm25": run, "m": {"q1": ["b"]}, "m + bm25": run}, data, "bm25")
    assert results["m + bm25"]["ndcg@10_gain_over_vectors"]["mean"] == 1
    assert results["m + bm25"]["ndcg@10_gain"]["mean"] == 0
    assert results["bm25"]["ndcg@10_by_type"]["single"]["mean"] == 1
    assert "| bm25 | 1.000 |" in table("bench", data, results, "bm25")
