"""The leakage check itself, and that every written training set went through it."""

import json
from pathlib import Path

import pytest
import yaml

from cortex_ml.data.leakage import TestContent, required_sets
from cortex_ml.data.training_pairs import Pair, tidy

PASSAGE = (
    "The lighthouse was finished in 1871 after two winters of delays. Its lamp burned whale oil at first, "
    "then paraffin, and the keeper climbed one hundred and forty steps every evening to light it."
)


@pytest.fixture
def test_content():
    content = TestContent()
    content.add("harbour", ["When was the lighthouse on the northern cape finished?"], [PASSAGE])
    content.add("bridge", ["Who designed the old iron bridge?"], ["Bridges need paint. " * 10])
    return content


@pytest.mark.parametrize(
    "question",
    [
        "When was the lighthouse on the northern cape finished?",
        "when was the lighthouse on the northern cape finished",
        "So when was the lighthouse on the northern cape finished?",
    ],
)
def test_finds_the_same_question(test_content, question):
    leak = test_content.leak(question, "")
    assert leak and (leak.test_set, leak.kind) == ("harbour", "question")


def test_finds_copied_and_partly_copied_passages(test_content):
    shorter = PASSAGE[: PASSAGE.index(" Its lamp")]
    longer = f"A page about the coast. {PASSAGE} Today it is a museum with a small cafe and a garden."
    for passage in (PASSAGE, PASSAGE.upper(), shorter, longer):
        leak = test_content.leak("", passage)
        assert leak and (leak.test_set, leak.kind) == ("harbour", "passage")


def test_leaves_other_text_alone(test_content):
    assert test_content.leak("Who designed the new stone bridge in Porto?", "") is None
    other = "The lighthouse was painted red in 1950. " + "Visitors like the view from the gallery. " * 5
    assert test_content.leak("When was it painted?", other) is None
    assert test_content.leak("", "") is None


def test_filter_keeps_order_and_gives_reasons(test_content):
    pairs = [
        Pair("What colour is it?", "", "It is a quiet harbour with many boats and a long wall.", "x"),
        Pair("How many steps?", "", PASSAGE, "x"),
        Pair("Who designed the old iron bridge?", "", "Nobody remembers the name of the engineer.", "x"),
        Pair("Where are the boats?", "", "It is a quiet harbour with many boats and a long wall.", "x"),
    ]
    clean, leaks = test_content.filter(pairs)
    assert clean == [pairs[0], pairs[3]]
    assert [(leak.test_set, leak.kind) for leak in leaks] == [("harbour", "passage"), ("bridge", "question")]


def test_tidy_drops_repeats_and_scraps():
    long = "This passage has more than enough words to count as a passage that can answer something useful."
    pairs = [
        Pair("What is this about?", "T", long, "a"),
        Pair("what is this about", "T", long + "\u200b", "b"),
        Pair("What?", "T", long, "a"),
        Pair("What is this about?", "T", "Too short.", "a"),
    ]
    kept, dropped = tidy(pairs)
    assert kept == pairs[:1]
    assert dropped == {"duplicate": 1, "too short": 2}


def known_files() -> set[str]:
    """Hashes of all files that some report in reports/data/ describes."""
    known = set()
    for report in Path("reports/data").glob("*.json"):
        digest = json.loads(report.read_text(encoding="utf-8"))["sha256"]
        known |= {digest} if isinstance(digest, str) else set(digest.values())
    return known


KNOWN = known_files()


@pytest.mark.parametrize("report", sorted(Path("reports/data").glob("*.json")), ids=lambda p: p.stem)
def test_written_training_sets_were_checked_against_every_test_set(report):
    manifest = json.loads(report.read_text(encoding="utf-8"))
    if "made_from" in manifest:  # New combinations of texts that were checked, so they must be the same.
        assert set(manifest["made_from"].values()) <= KNOWN
        return
    assert manifest["remaining_leaks"] == 0
    assert set(required_sets()) <= set(manifest["checked_against"])


def test_training_never_uses_a_test_repository():
    test_sets = yaml.safe_load(Path("configs/retrieval_baselines.yaml").read_text())["datasets"].values()
    forbidden = {s["repo"] for s in test_sets if "repo" in s}
    for config in ("training_pairs", "forum_pairs"):
        for source in yaml.safe_load(Path(f"configs/{config}.yaml").read_text())["sources"].values():
            assert source["repo"] not in forbidden
            assert all("train" in f for f in source["files"])


def test_open_texts_do_not_come_from_a_test_repository():
    test_sets = yaml.safe_load(Path("configs/retrieval_baselines.yaml").read_text())["datasets"].values()
    sources = yaml.safe_load(Path("configs/open_texts.yaml").read_text())["sources"].values()
    assert not {s["repo"] for s in sources} & {s.get("repo") for s in test_sets}


def test_forum_sites_behind_a_test_set_are_not_used():
    files = yaml.safe_load(Path("configs/forum_pairs.yaml").read_text())["sources"]["forum"]["files"]
    assert not [f for f in files if f.startswith(("data/money.", "data/quant."))]
