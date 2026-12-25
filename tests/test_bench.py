"""Checks the promises CortexBench makes, on the plan and on dry-run documents."""

import dataclasses
import json
from collections import Counter, defaultdict
from datetime import date

import pytest

from cortex_ml.data.bench.build import BenchDocument, load_plan, write_jsonl
from cortex_ml.data.bench.build import main as build_main
from cortex_ml.data.bench.correct import correct_documents, correct_questions
from cortex_ml.data.bench.review import bench_hash, make_page, make_report
from cortex_ml.data.bench.values import MONTHS
from cortex_ml.data.bench.write import (
    plain_model,
    problems,
    remove_placeholders,
    split_dates,
    strip_wrapping,
    usable_rewrite,
    write_documents,
)
from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.evaluate.answers import contains


@pytest.fixture(scope="module", params=["dev", "test"])
def bench(request):
    documents, questions, names = load_plan(request.param)
    texts = {}
    left = write_documents(documents, plain_model(documents), lambda d, t: texts.update({d.id: t}))
    assert not left
    return documents, questions, names, texts


def test_size_and_mix(bench):
    documents, questions, _, _ = bench
    libraries = len({d.library for d in documents})
    assert len(documents) == 56 * libraries
    per_thread = {"single": 5, "updated": 2, "temporal": 2, "contradiction": 1, "multi": 3, "unanswerable": 2}
    assert Counter(q.type for q in questions) == {k: 7 * libraries * v for k, v in per_thread.items()}
    assert len({q.id for q in questions}) == len(questions)
    assert len({q.text for q in questions}) == len(questions)


def test_the_answer_is_in_the_named_documents(bench):
    _, questions, _, texts = bench
    for q in questions:
        joined = "\n".join(texts[d] for d in q.documents)
        if q.text.startswith("When did I"):
            continue  # The answer is the date of the document, see the next test.
        for spellings in q.required:
            assert any(contains(joined, s) for s in spellings), q


def test_date_questions_point_to_the_day_the_document_was_written(bench):
    documents, questions, _, _ = bench
    day = {d.id: d.day for d in documents}
    asked = [q for q in questions if q.text.startswith("When did I")]
    assert asked
    for q in asked:
        assert day[q.documents[0]] in q.required[0]


def test_no_other_document_of_the_thread_gives_the_answer(bench):
    documents, questions, _, texts = bench
    of_thread = defaultdict(list)
    for d in documents:
        of_thread[d.thread].append(d.id)
    for q in questions:
        if q.type == "unanswerable" or q.text.startswith("When did I"):
            continue
        for other in set(of_thread[q.thread]) - set(q.documents):
            for spellings in q.required:
                # "28 October" does not say that the luggage limit is 28 kg.
                is_number = spellings[0].replace(",", "").isdigit()
                text = split_dates(texts[other])[1] if is_number else texts[other]
                assert not contains(text, spellings[0]), (q, other)


def test_two_document_questions_need_both(bench):
    _, questions, _, texts = bench
    for q in (q for q in questions if q.type == "multi"):
        first, second = q.documents
        assert not any(contains(texts[first], s) for s in q.required[0])
        assert not contains(texts[second], q.thread)


def test_updated_questions_use_the_newest_document(bench):
    documents, questions, _, _ = bench
    day = {d.id: d.day for d in documents}
    for q in (q for q in questions if q.type == "updated"):
        assert q.other_time_documents
        assert all(day[old] < day[q.documents[0]] < q.asked_on for old in q.other_time_documents)
        assert not {s.lower() for s in q.other_times} & {s.lower() for s in q.required[0]}


def test_past_questions_ask_about_a_month_when_the_value_was_true(bench):
    documents, questions, _, _ = bench
    day = {d.id: date.fromisoformat(d.day) for d in documents}
    asked = [q for q in questions if q.type == "temporal" and q.text.startswith("In ")]
    assert asked
    for q in asked:
        month, year = q.text[3:].split(",")[0].split()
        first = date(int(year), MONTHS.index(month) + 1, 1)
        assert day[q.documents[0]] < first
        assert min(day[d] for d in q.other_time_documents) > first.replace(day=28)


def test_dev_and_test_share_nothing():
    dev, test = load_plan("dev"), load_plan("test")
    assert not {d.thread for d in dev[0]} & {d.thread for d in test[0]}
    assert not {q.text for q in dev[1]} & {q.text for q in test[1]}


def test_plans_are_repeatable():
    assert load_plan("dev")[1] == load_plan("dev")[1]


@pytest.fixture
def document():
    documents, _, _ = load_plan("test")
    document = next(d for d in documents if d.id == "ceramics-20")
    text = plain_model([document])([[{"content": ""}, {"content": _prompt(document)}]])[0]
    assert problems(document, text) == []
    return document, text


def _prompt(document):
    from cortex_ml.data.bench.write import document_prompt

    return document_prompt(document)[1]["content"]


@pytest.mark.parametrize(
    "addition, complaint",
    [
        ("It took 7 tries.", 'number "7"'),
        ("We talked on 3 February.", 'date "3 february"'),
        ("The photographer came by.", '"photograph"'),
        ("Best,\n[Your Name]", 'gap like "[Your Name]"'),
        ("word " * 400, "words"),
        ("After that we sat down and talked about all the", "middle of a sentence"),
    ],
)
def test_invented_details_are_rejected(document, addition, complaint):
    planned, text = document
    assert any(complaint in p for p in problems(planned, f"{text} {addition}"))


def test_a_value_that_is_only_asked_about_is_rejected(document):
    planned, text = document
    fact = planned.statements[0].text
    asked = text.replace(fact, f"Is it true that {fact[:-1]}?")
    assert any("do not only ask" in p for p in problems(planned, asked))
    assert problems(planned, f"{asked} {fact}") == []


def test_missing_facts_and_values_from_elsewhere_are_rejected(document):
    planned, text = document
    value = planned.statements[0].values[0]
    assert any("must clearly say" in p for p in problems(planned, text.replace(value.text, "something")))
    name = next(f for f in planned.forbidden if f.isalpha())
    assert any(name in p for p in problems(planned, f"{text} Ask {name}."))


def test_a_number_written_as_words_is_sent_back_with_a_clear_reason():
    documents, _, _ = load_plan("dev")
    planned = next(d for d in documents if d.id == "theatre-30")
    text = plain_model([planned])([[{"content": _prompt(planned)}]])[0]
    assert problems(planned, f"{text} We reviewed the plan.") == []
    found = problems(planned, text.replace("18 euros", "eighteen euros"))
    assert len(found) == 1 and 'Copy "18 euros" exactly, with numbers in digits.' in found[0]


def test_its_own_date_is_allowed(document):
    planned, text = document
    day = date.fromisoformat(planned.day)
    assert problems(planned, f"{text} Written on {day.day} {day:%B}.") == []


def test_replies_are_unwrapped():
    assert strip_wrapping("<think>\nhm\n</think>\n\n```text\nHello\n```") == "Hello"


def test_rewrites_must_keep_the_meaning():
    _, questions, names = load_plan("test")
    q = next(q for q in questions if q.type == "temporal" and q.text.startswith("In "))
    month = q.text[3:].split(",")[0]
    assert usable_rewrite(q, names[q.thread], f"what was planned for {q.thread} back in {month}?")
    assert not usable_rewrite(q, names[q.thread], f"what was planned for {q.thread}?")
    assert not usable_rewrite(q, names[q.thread], f"what was planned in {month}?")
    assert not usable_rewrite(q, names[q.thread], f"This was planned for {q.thread} in {month}.")
    assert not usable_rewrite(q, names[q.thread], f"what were the 6 plans for {q.thread} in {month}?")
    answer = dataclasses.replace(q, required=[["blue"]])
    assert not usable_rewrite(answer, names[q.thread], f"was {q.thread} blue in {month}?")


def test_rewrites_must_ask_for_the_same_kind_of_answer():
    _, questions, names = load_plan("test")
    by_id = {q.id: q for q in questions}
    for name, rewrite in {
        "ecology-1-q05": "Who's helping with the Skelling moth transect?",
        "travel-1-q11": "Who has the phone extension of the person organizing the Bergen weekend?",
        "travel-6-q06": "When does the Galway road trip start in June 2025?",
        "travel-0-q04": "When does the Azores week begin?",
    }.items():
        assert not usable_rewrite(by_id[name], names[by_id[name].thread], rewrite), name
    contact = by_id["travel-0-q12"]
    assert usable_rewrite(contact, names[contact.thread], contact.text.replace("Who is", "Who's"))


def test_placeholders_are_removed_without_touching_other_text():
    assert remove_placeholders("Dear [Name],\n\nAll good.\n\nBest,  \n[Your Name]  \n2025-10-12") == (
        "Dear,\n\nAll good.\n\nBest,  \n2025-10-12"
    )
    assert remove_placeholders("It takes [1] day.") == "It takes [1] day."


def test_corrections_change_only_what_they_name():
    _, questions, _ = load_plan("test")
    raw = [dataclasses.asdict(q) | {"text": f"reworded {q.id}?"} for q in questions]
    corrections = {
        "planned_wording": [[questions[0].id]],
        "questions": {questions[1].id: "New?"},
        "documents": {"a": [["old", "new"]]},
    }
    fixed = correct_questions(raw, questions, corrections)
    assert [q.text for q in fixed[:3]] == [questions[0].text, "New?", f"reworded {questions[2].id}?"]
    assert [q.required for q in fixed] == [q.required for q in questions]
    row = {
        "id": "a",
        "library": "x",
        "title": "t",
        "day": "2025-01-01",
        "text": "an old text",
        "origin": "written",
    }
    assert correct_documents([row], corrections)[0].text == "an new text"
    with pytest.raises(ValueError, match="exactly once"):
        correct_documents([row | {"text": "nothing"}], corrections)


@pytest.fixture
def bench_folder(tmp_path):
    documents, questions, _ = load_plan("dev")
    texts = {}
    write_documents(documents, plain_model(documents), lambda d, t: texts.update({d.id: t}))
    texts[documents[0].id] += " </script><b>hello</b>"
    write_jsonl(
        tmp_path / "documents.jsonl",
        [BenchDocument(d.id, d.library, d.title, d.day, texts[d.id], "written") for d in documents],
    )
    write_jsonl(tmp_path / "questions.jsonl", questions)
    return tmp_path


def test_review_page_covers_every_type_and_shows_documents(bench_folder):
    page = make_page(bench_folder, 60)
    assert page.count("</script>") == 1
    start = page.index("const data = ") + len("const data = ")
    data = json.loads(page[start : page.index(";\n", start)])
    kinds = Counter(item["type"] for item in data["items"])
    assert abs(len(data["items"]) - 60) <= 3
    assert set(kinds) == {"single", "updated", "temporal", "contradiction", "multi", "unanswerable"}
    assert all(item["shown"] for item in data["items"])
    assert make_page(bench_folder, 60) == page


def test_review_report_counts_verdicts_and_refuses_another_version(bench_folder):
    questions = read_jsonl(bench_folder / "questions.jsonl")
    good, bad = questions[0]["id"], questions[1]["id"]
    verdicts = {good: {"verdict": "good", "note": ""}, bad: {"verdict": "bad", "note": "two answers"}}
    review = {"bench": bench_hash(bench_folder), "verdicts": verdicts}
    report = make_report(bench_folder, [(bench_folder, review)])
    assert (report["reviewed"], report["good"]) == (2, 1)
    assert report["problems"] == [{"id": bad, "note": "two answers"}]
    with pytest.raises(SystemExit, match="another version"):
        make_report(bench_folder, [(bench_folder, {"bench": "0" * 16, "verdicts": verdicts})])


def test_a_verdict_does_not_count_after_the_question_changed(bench_folder, tmp_path_factory):
    questions, documents = (read_jsonl(bench_folder / f"{n}.jsonl") for n in ("questions", "documents"))
    newer = tmp_path_factory.mktemp("newer")
    reworded, edited, same = questions[0], questions[-3], questions[20]
    assert not {*edited["documents"]} & {*same["documents"], *same["other_time_documents"]}
    verdicts = {q["id"]: {"verdict": "good", "note": ""} for q in (reworded, edited, same)}
    review = {"bench": bench_hash(bench_folder), "verdicts": verdicts}
    reworded["text"] = "Something else?"
    for d in documents:
        d["text"] += " More." if d["id"] in edited["documents"] else ""
    for name, rows in (("questions", questions), ("documents", documents)):
        (newer / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    report = make_report(newer, [(bench_folder, review)])
    assert (report["reviewed"], report["by_type"]) == (1, {same["type"]: 1})


def test_an_interrupted_build_continues(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("cortex_ml.data.bench.build.distractors", lambda split: [])
    command = ["build", "--split", "dev", "--writer", "plain", "--out", str(tmp_path)]
    monkeypatch.setattr("sys.argv", [*command, "--limit", "5"])
    build_main()
    drafts = tmp_path / "dev" / "accepted-plain.jsonl"
    first = drafts.read_text(encoding="utf-8")
    assert len(first.splitlines()) == 5 and not (tmp_path / "dev" / "manifest.json").exists()
    monkeypatch.setattr("sys.argv", command)
    build_main()
    assert drafts.read_text(encoding="utf-8").startswith(first)
    assert len(drafts.read_text(encoding="utf-8").splitlines()) == 112
    manifest = json.loads((tmp_path / "dev" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["documents"] == 112 and sum(manifest["questions"].values()) == 210
