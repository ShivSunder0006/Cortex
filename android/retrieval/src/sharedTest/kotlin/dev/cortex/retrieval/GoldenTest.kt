package dev.cortex.retrieval

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Compares with the Python reference. The files come from `cortex_ml/export/golden.py`. */
class GoldenTest {
    private fun file(name: String) =
        JSONObject(checkNotNull(javaClass.getResource("/$name.json")).readText(Charsets.UTF_8))

    @Test
    fun charactersAreTreatedAlike() {
        val ranges = file("characters").getJSONObject("ranges")
        val rules = mapOf(
            "space" to Characters::isSpace,
            "word" to Characters::isWord,
            "letter" to Characters::isLetter,
            "decimal" to Characters::isDecimal,
            "lower" to Characters::isLower,
        )
        fun set(name: String) = java.util.BitSet().apply {
            ranges.getJSONArray(name).arrays().forEach { set(it.getInt(0), it.getInt(1) + 1) }
        }
        // Each system knows a different set of characters. Those that one does not know cannot agree.
        val unknown = set("unknown")
        val shared = (0..Character.MAX_CODE_POINT).filter {
            !unknown[it] && Character.getType(it) != Character.UNASSIGNED.toInt()
        }
        assertTrue("Only ${shared.size} characters compared", shared.size > 250_000)
        for ((name, rule) in rules) {
            val expected = set(name)
            val different = shared.filter { rule(it) != expected[it] }
            assertTrue("$name: ${different.take(20).map(Int::toHexString)}", different.isEmpty())
        }
    }

    @Test
    fun textIsCleanedAlike() = file("clean").getJSONArray("cases").arrays().forEach {
        assertEquals(it.getString(1), TextCleaner.clean(it.getString(0)))
    }

    @Test
    fun documentsAreSplitAlike() {
        val golden = file("chunks")
        assertEquals(golden.getInt("version"), Chunker.VERSION)
        for (case in golden.getJSONArray("cases").objects()) {
            checkChunks(case) { (it.codePointCount(0, it.length) + 3) / 4 }
        }
    }

    @Test
    fun answerWordsAreAlike() = file("answers").getJSONArray("words").arrays().forEach {
        assertEquals(it.getString(0), it.getJSONArray(1).strings(), ShortAnswers.words(it.getString(0)))
    }

    @Test
    fun passagesStartAlike() = file("answers").getJSONArray("passages").arrays().forEach {
        assertEquals(it.getString(3), ShortAnswers.passageText(it.getString(0), it.getString(1), it.getString(2)))
    }

    @Test
    fun answersAreFoundAlike() {
        for (case in file("answers").getJSONArray("spans").objects()) {
            val passage = case.getString("passage")
            val offsets = case.getJSONArray("offsets").arrays().map { it.getInt(0) until it.getInt(1) }
            val windows =
                ShortAnswers.windows(1, 2, case.getJSONArray("question_ids").ints(), case.getJSONArray("passage_ids").ints(), offsets)
            val expected = case.getJSONArray("windows").arrays()
            assertEquals(expected.size, windows.size)
            for ((e, w) in expected.zip(windows)) {
                assertEquals(e.getInt(0), w.first)
                assertArrayEquals(e.getJSONArray(1).ints(), w.ids)
            }
            val marks = case.getJSONArray("marks").arrays().map { m -> FloatArray(m.length()) { m.getDouble(it).toFloat() } }
            val span = case.optJSONArray("span")?.let { AnswerSpan(it.getString(0), it.getDouble(1).toFloat()) }
            val found = ShortAnswers.bestSpan(passage, windows, marks)
            assertEquals(span, found?.copy(start = 0))
            if (found != null) assertTrue(passage.startsWith(found.text, found.start))
        }
    }

    @Test
    fun answersAreChosenAlike() {
        for (case in file("answers").getJSONArray("choices").objects()) {
            val spans = case.getJSONArray("spans").arrays().map { AnswerSpan(it.getString(0), it.getDouble(1).toFloat()) }
            val days = case.getJSONArray("days").strings()
            val least = case.getDouble("least").toFloat()
            val margin = case.getDouble("margin").toFloat()
            assertEquals(case.toString(), case.getString("answer"), ShortAnswers.answerText(spans, days, least, margin))
        }
    }

    @Test
    fun tokenPlacesCoverWholeCharacters() {
        val bytes = "a é🔥".toByteArray()
        val pieces = listOf(bytes.copyOfRange(0, 3), bytes.copyOfRange(3, 5), bytes.copyOfRange(5, bytes.size))
        assertEquals(listOf(0 until 3, 2 until 5, 3 until 5), ShortAnswers.offsets("a é🔥", pieces))
    }
}

internal fun checkChunks(case: JSONObject, count: (String) -> Int) {
    val title = case.getString("title")
    val document = case.getString("document")
    val chunks = Chunker(case.getInt("max"), case.getInt("overlap"), count).chunk(document)
    assertEquals(
        case.getJSONArray("chunks").arrays().map { Triple(it.getInt(0), it.getInt(1), it.getString(2)) },
        chunks.map { Triple(it.start, it.end, it.heading) },
    )
    chunks.forEach { assertEquals(document.substring(it.start, it.end), it.text) }
    assertEquals(case.getJSONArray("search").strings(), chunks.map { Chunker.searchText(title, it) })
}

internal fun JSONArray.arrays() = List(length(), ::getJSONArray)
internal fun JSONArray.objects() = List(length(), ::getJSONObject)
internal fun JSONArray.strings() = List(length(), ::getString)
internal fun JSONArray.ints() = IntArray(length(), ::getInt)
