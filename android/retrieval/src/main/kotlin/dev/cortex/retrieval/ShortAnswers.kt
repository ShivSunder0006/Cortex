package dev.cortex.retrieval

import java.text.Normalizer

/** `[CLS] question [SEP] part of the passage [SEP]` */
class AnswerWindow(
    val ids: IntArray,
    /** Where the passage starts in [ids]. */
    val first: Int,
    /** For each passage piece, where it starts and ends in the passage text. */
    val offsets: List<IntRange>,
)

/** @param score how much better than "no answer", @param start where the text is in the passage */
data class AnswerSpan(val text: String, val score: Float, val start: Int = 0)

/**
 * Port of `cortex_ml/generation/spans.py`. Golden files compare both.
 *
 * CortexAnswer gives every piece two numbers: "the answer starts here" and "it ends here". The first piece, [CLS],
 * stands for "there is no answer in this passage".
 */
object ShortAnswers {
    const val MAX_TOKENS = 384
    const val QUESTION_TOKENS = 64
    const val NOT_FOUND = "Not found in your documents."
    private const val STRIDE = 128
    private const val ANSWER_TOKENS = 30

    /** @param day `YYYY-MM-DD`, or empty */
    fun passageText(title: String, text: String, day: String = ""): String {
        val head = if (title.isNotEmpty() && day.isNotEmpty()) "$title ($day)" else title.ifEmpty { day }
        return if (head.isEmpty()) text else "$head\n$text"
    }

    /**
     * Where each token is in [text], from the raw bytes of the tokens. The end is not included.
     * A token that holds a part of a character counts as the whole character.
     *
     * @param text must be joined (NFC), because the tokenizer joins accents too
     */
    fun offsets(text: String, pieces: List<ByteArray>): List<IntRange> {
        val points = text.codePoints32()
        val bytesTotal = points.sumOf(::utf8Length)
        require(pieces.sumOf { it.size } == bytesTotal) { "The tokens do not cover the text" }
        val startOf = IntArray(bytesTotal + 1)
        val endOf = IntArray(bytesTotal + 1)
        var byte = 0
        var char = 0
        for (c in points) {
            val next = char + Character.charCount(c)
            for (i in 0 until utf8Length(c)) {
                startOf[byte] = char
                endOf[++byte] = next
            }
            char = next
        }
        var at = 0
        return pieces.map { piece ->
            val start = startOf[at]
            at += piece.size
            start until endOf[at]
        }
    }

    private fun utf8Length(c: Int) = if (c < 0x80) 1 else if (c < 0x800) 2 else if (c < 0x10000) 3 else 4

    /** Long passages are read in parts that overlap. */
    fun windows(cls: Int, sep: Int, question: IntArray, passage: IntArray, offsets: List<IntRange>): List<AnswerWindow> {
        require(passage.size == offsets.size)
        val start = intArrayOf(cls, *question.copyOf(minOf(question.size, QUESTION_TOKENS)), sep)
        val room = MAX_TOKENS - start.size - 1
        return buildList {
            var begin = 0
            while (true) {
                val end = minOf(begin + room, passage.size)
                add(AnswerWindow(start + passage.copyOfRange(begin, end) + sep, start.size, offsets.subList(begin, end)))
                if (begin + room >= passage.size) break
                begin += room - STRIDE
            }
        }
    }

    /**
     * @param marks for each window two numbers per piece, start and end, one after the other
     * @return null if no span has a word in it
     */
    fun bestSpan(passage: String, windows: List<AnswerWindow>, marks: List<FloatArray>): AnswerSpan? {
        require(windows.size == marks.size)
        val nothing = marks.minOf { it[0] + it[1] }
        var best: AnswerSpan? = null
        for ((window, x) in windows.zip(marks)) {
            val n = window.offsets.size
            for (length in 0 until minOf(n, ANSWER_TOKENS)) {
                var top = -1
                var topScore = Float.NEGATIVE_INFINITY
                for (i in 0 until n - length) {
                    val score = x[2 * (window.first + i)] + x[2 * (window.first + i + length) + 1]
                    if (score > topScore) {
                        top = i
                        topScore = score
                    }
                }
                val score = topScore - nothing
                if (top < 0 || (best != null && score <= best.score)) continue
                val from = window.offsets[top].first
                val to = window.offsets[top + length].last + 1
                val raw = if (from < to) passage.substring(from, to) else ""
                val text = raw.strip()
                if (words(text).isNotEmpty()) best = AnswerSpan(text, score, from + raw.indexOf(text))
            }
        }
        return best
    }

    /**
     * Which passages to show an answer from: none, one or two, the newer passage first.
     *
     * @param days `YYYY-MM-DD` of each passage
     * @param least the score an answer needs
     * @param margin a second, different answer is shown if it is at most this much worse
     */
    fun choose(spans: List<AnswerSpan?>, days: List<String>, least: Float, margin: Float): List<Int> {
        val order = spans.indices.filter { i -> spans[i].let { it != null && it.score >= least } }
            .sortedByDescending { spans[it]!!.score }
        val top = order.firstOrNull() ?: return emptyList()
        val second = order.drop(1)
            .takeWhile { spans[it]!!.score >= spans[top]!!.score - margin }
            .firstOrNull { words(spans[it]!!.text) != words(spans[top]!!.text) }
        return listOfNotNull(top, second).sortedByDescending { days[it] }
    }

    /** True if one answer only says a part of the other, as "Adam" and "Adam optimizer". Python has no such rule. */
    fun overlap(a: String, b: String): Boolean {
        val (short, long) = listOf(words(a), words(b)).sortedBy { it.size }
        return long.windowed(short.size).any { it == short }
    }

    /** The same as one line of text, for example `42,000 euros [2].` */
    fun answerText(spans: List<AnswerSpan?>, days: List<String>, least: Float, margin: Float): String =
        choose(spans, days, least, margin).joinToString(" ") { "${spans[it]!!.text} [${it + 1}]." }.ifEmpty { NOT_FOUND }

    /** Lowercase words without punctuation or articles. "3.5" stays whole, "1,200" becomes "1200". */
    internal fun words(text: String): List<String> {
        val all = Normalizer.normalize(text, Normalizer.Form.NFKC).lowercase().codePoints32()
        val c = all.filterIndexed { i, x -> x != ','.code || !isThousandsComma(all, i) }.toIntArray()
        val out = mutableListOf<String>()
        var i = 0
        while (i < c.size) {
            val end = numberEnd(c, i).takeIf { it > i } ?: wordEnd(c, i)
            if (end > i) out += c.text(i, end)
            i = maxOf(end, i + 1)
        }
        return out.filter { it !in ARTICLES }
    }

    private fun isThousandsComma(c: IntArray, i: Int): Boolean =
        i > 0 && Characters.isDecimal(c[i - 1]) &&
            i + 3 < c.size && (1..3).all { Characters.isDecimal(c[i + it]) } &&
            (i + 4 == c.size || !Characters.isWord(c[i + 4]))

    /** End of a number with parts, such as `3.5` or `2026-03-01`. The start itself if there is none. */
    private fun numberEnd(c: IntArray, start: Int): Int {
        fun digits(from: Int): Int {
            var i = from
            while (i < c.size && Characters.isDecimal(c[i])) i++
            return i
        }
        var end = digits(start)
        if (end == start) return start
        var parts = 0
        while (end < c.size && c[end] in SEPARATORS) {
            val next = digits(end + 1)
            if (next == end + 1) break
            end = next
            parts++
        }
        return if (parts > 0) end else start
    }

    private fun wordEnd(c: IntArray, start: Int): Int {
        var i = start
        while (i < c.size && c[i] != '_'.code && Characters.isWord(c[i])) i++
        return i
    }

    private val ARTICLES = setOf("a", "an", "the")
    private val SEPARATORS = ".:/-".codePoints32()
}
