package dev.cortex.retrieval

import kotlin.math.abs

/** A continuous part of the document: `text == document.substring(start, end)`. */
data class Chunk(val start: Int, val end: Int, val text: String, val heading: String)

/**
 * Port of `chunk` in `cortex_ml/retrieval/text.py`. Golden files compare both.
 *
 * Packs whole sentences into chunks. The last sentences of a chunk are repeated in the next one. A heading starts a
 * new chunk once the current one is at least half full. Works on code points, as Python does, and gives back
 * ordinary Kotlin positions.
 *
 * @param count number of tokens of a text, without special tokens
 */
class Chunker(
    private val maxTokens: Int = MAX_TOKENS,
    private val overlapTokens: Int = OVERLAP_TOKENS,
    private val count: (String) -> Int,
) {
    /** @param document must come from [TextCleaner.clean] */
    fun chunk(document: String): List<Chunk> {
        val doc = document.codePoints32()
        val units = Splitter(doc).units().flatMap { splitLong(doc, it) }
        if (units.isEmpty()) return emptyList()
        val sizes = units.map { count(doc.text(it.start, it.end)) }
        val position = Positions(doc)
        val chunks = mutableListOf<Chunk>()
        var first = 0
        var total = 0

        fun close(last: Int) {
            val start = units[first].start
            val end = units[last].end
            chunks += Chunk(position.of(start), position.of(end), doc.text(start, end), units[first].heading)
        }

        for ((i, unit) in units.withIndex()) {
            val sectionBreak = unit.newSection && total * 2 >= maxTokens
            if (i > first && (total + sizes[i] > maxTokens || sectionBreak)) {
                close(i - 1)
                var keep = i
                if (!sectionBreak) {
                    var carried = 0
                    while (keep - 1 > first && carried + sizes[keep - 1] <= overlapTokens) {
                        keep--
                        carried += sizes[keep]
                    }
                    if (carried + sizes[i] > maxTokens) keep = i
                }
                first = keep
                total = (keep until i).sumOf { sizes[it] }
            }
            total += sizes[i]
        }
        close(units.lastIndex)
        return chunks
    }

    /** Cuts a unit that is too long at the word border closest to its middle, again and again. */
    private fun splitLong(doc: IntArray, unit: TextUnit): List<TextUnit> {
        if (unit.end - unit.start < 2 || count(doc.text(unit.start, unit.end)) <= maxTokens) return listOf(unit)
        val twiceMiddle = unit.start + unit.end
        var cut = -1
        var isFirstWord = true
        for (i in unit.start until unit.end) {
            val startsWord = !Characters.isSpace(doc[i]) && (i == unit.start || Characters.isSpace(doc[i - 1]))
            if (!startsWord) continue
            if (!isFirstWord && (cut < 0 || abs(2 * i - twiceMiddle) < abs(2 * cut - twiceMiddle))) cut = i
            isFirstWord = false
        }
        if (cut < 0) cut = twiceMiddle / 2
        var leftEnd = cut
        while (Characters.isSpace(doc[leftEnd - 1])) leftEnd--
        return splitLong(doc, unit.copy(end = leftEnd)) + splitLong(doc, unit.copy(start = cut, newSection = false))
    }

    /** Turns code point positions into Kotlin positions. Must be asked in any order, so it keeps a table. */
    private class Positions(doc: IntArray) {
        private val table = IntArray(doc.size + 1).also {
            for (i in doc.indices) it[i + 1] = it[i] + Character.charCount(doc[i])
        }

        fun of(index: Int): Int = table[index]
    }

    companion object {
        /** Raise together with the Python constant. The app then indexes every document again. */
        const val VERSION = 1
        const val MAX_TOKENS = 256
        const val OVERLAP_TOKENS = 32

        /** What search reads, for keywords and for vectors. The title and heading say what a chunk is about. */
        fun searchText(title: String, chunk: Chunk): String {
            val heading = chunk.heading.codePoints32()
            val text = chunk.text.codePoints32()
            val beginning = text.text(0, minOf(text.size, heading.size + 8))
            return buildList {
                if (title.isNotEmpty()) add(title)
                if (heading.isNotEmpty() && chunk.heading != title && chunk.heading !in beginning) add(chunk.heading)
                add(chunk.text)
            }.joinToString("\n")
        }
    }
}

internal data class TextUnit(val start: Int, val end: Int, val heading: String, val newSection: Boolean)

/** Splits into sentences, or into lines inside lists and code. Headings start a new section. */
private class Splitter(private val doc: IntArray) {
    private val units = mutableListOf<TextUnit>()
    private var heading = ""
    private var newSection = false
    private var paragraphStart = -1
    private var paragraphEnd = -1

    fun units(): List<TextUnit> {
        var inCode = false
        var start = 0
        while (start <= doc.size) {
            var end = start
            while (end < doc.size && doc[end] != '\n'.code) end++
            val fence = isFence(start, end)
            val title = if (inCode || fence) null else headingOf(start, end)
            when {
                inCode || fence -> {
                    flush()
                    add(start, end)
                    inCode = inCode != fence
                }
                title != null -> {
                    flush()
                    heading = title
                    newSection = true
                    add(start, end)
                }
                skipSpaces(start, end) == end -> flush()
                isListItem(start, end) -> {
                    flush()
                    add(start, end)
                }
                else -> {
                    if (paragraphStart < 0) paragraphStart = start
                    paragraphEnd = end
                }
            }
            start = end + 1
        }
        flush()
        return units
    }

    private fun add(start: Int, end: Int) {
        if (skipSpaces(start, end) == end) return
        units += TextUnit(start, end, heading, newSection)
        newSection = false
    }

    private fun flush() {
        if (paragraphStart < 0) return
        var previous = paragraphStart
        for (cut in sentenceEnds(paragraphStart, paragraphEnd) + paragraphEnd) {
            previous = skipSpaces(previous, cut)
            add(previous, cut)
            previous = cut
        }
        paragraphStart = -1
    }

    /** Positions right after each sentence, not counting the space that follows. */
    private fun sentenceEnds(from: Int, to: Int): List<Int> {
        val ends = mutableListOf<Int>()
        var i = from
        while (i < to) {
            if (!isEndMark(doc[i])) {
                i++
                continue
            }
            val mark = i
            while (i < to && isEndMark(doc[i])) i++
            while (i < to && isCloser(doc[i])) i++
            if (i >= to || !Characters.isSpace(doc[i])) continue
            if (!goesOn(from, mark, i, to)) ends += i
        }
        return ends
    }

    /** True if the mark does not end a sentence: "Dr.", "J. Smith", "Fig. 2", or a lowercase letter follows. */
    private fun goesOn(from: Int, mark: Int, end: Int, to: Int): Boolean {
        val windowEnd = minOf(to, end + 12)
        val next = skipSpaces(end, windowEnd).takeIf { it < windowEnd }?.let { doc[it] }
        if (next != null && Characters.isLower(next)) return true
        if (end - mark != 1 || doc[mark] != '.'.code) return false
        val windowStart = maxOf(from, mark - 12)
        // Python's `$` also matches before a line break at the end, so "Dr\n." counts as "Dr.".
        val wordEnd = if (mark > windowStart && doc[mark - 1] == '\n'.code) mark - 1 else mark
        var wordStart = wordEnd
        while (wordStart > windowStart && (Characters.isWord(doc[wordStart - 1]) || doc[wordStart - 1] == '.'.code)) wordStart--
        val before = doc.text(wordStart, wordEnd).lowercase()
        return before in ABBREVIATIONS ||
            (before.codePointCount(0, before.length) == 1 && Characters.isLetter(before.codePointAt(0))) ||
            (before in BEFORE_NUMBERS && next != null && Characters.isDecimal(next))
    }

    private fun skipSpaces(start: Int, end: Int): Int {
        var i = start
        while (i < end && Characters.isSpace(doc[i])) i++
        return i
    }

    private fun isFence(start: Int, end: Int): Boolean {
        val i = skipSpaces(start, end)
        return i + 3 <= end && (i until i + 3).all { doc[it] == '`'.code }
    }

    /** `## Title` gives "Title". */
    private fun headingOf(start: Int, end: Int): String? {
        var i = start
        while (i < end && doc[i] == '#'.code) i++
        if (i - start !in 1..6) return null
        val afterMarks = i
        while (i < end && doc[i] == ' '.code) i++
        return if (i == afterMarks || i == end) null else doc.text(i, end).strip()
    }

    /** `- item`, `* item`, `+ item`, `• item`, `1. item` or `1) item`. */
    private fun isListItem(start: Int, end: Int): Boolean {
        var i = skipSpaces(start, end)
        if (i == end) return false
        if (doc[i] in BULLETS) {
            i++
        } else {
            val digits = i
            while (i < end && Characters.isDecimal(doc[i])) i++
            if (i == digits || i == end || (doc[i] != '.'.code && doc[i] != ')'.code)) return false
            i++
        }
        return i < end && Characters.isSpace(doc[i])
    }

    private fun isEndMark(c: Int) = c == '.'.code || c == '!'.code || c == '?'.code

    private fun isCloser(c: Int) = c in CLOSERS

    private companion object {
        val ABBREVIATIONS = setOf("mr", "mrs", "ms", "dr", "prof", "st", "vs", "e.g", "i.e")
        val BEFORE_NUMBERS = setOf("no", "fig", "vol", "p", "pp")
        val CLOSERS = "\"')]\u201d\u2019".codePoints32()
        val BULLETS = "-*+\u2022".codePoints32()
    }
}
