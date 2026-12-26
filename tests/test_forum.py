from cortex_ml.data.forum import cut, plain_text, read_post, short_question


def test_plain_text_leaves_out_code_and_quotes():
    text, skipped = plain_text(
        "<p>Use a <b>wide</b> pan &amp; low heat.</p><pre><code>x = 1</code></pre><p>Then<br/>wait.</p>"
    )
    assert text == "Use a wide pan & low heat.\nThen\nwait."
    assert skipped == 5


def test_only_questions_that_make_sense_alone_are_used():
    post = "I bought a pan. Will it work for them? How do I season a cast iron pan without an oven?\nThanks!"
    assert short_question(post) == "How do I season a cast iron pan without an oven?"
    assert short_question("Is this normal? What should I do about it?") is None
    assert short_question("Cast iron pans need seasoning.") is None


def test_long_answers_end_with_a_whole_sentence():
    assert cut("One two three. Four five six.\nSeven eight.", 7) == "One two three. Four five six."
    assert cut("One two three. Four five six.\nSeven eight.", 4) == "One two three."
    assert cut("One two.\nThree four.", 10) == "One two.\nThree four."


def test_the_best_answer_is_taken_with_its_author():
    row = {
        "question": "<p>How do I season a cast iron pan without an oven?</p>",
        "metadata": ["https://x.com/questions/1", "https://x.com", "https://x.com/users/1"],
        "answers": [
            {"answer_id": 5, "author": "A", "pm_score": 1, "selected": False, "text": "<p>No idea.</p>"},
            {"answer_id": 6, "author": "B&amp;C", "pm_score": 4, "selected": True, "text": "<p>Use oil.</p>"},
        ],
    }
    post = read_post(row, min_score=2, max_words=50)
    assert post is not None
    assert (post.answer, post.credit) == ("Use oil.", "B&C, https://x.com/a/6")
    assert read_post(row, min_score=5, max_words=50) is None
