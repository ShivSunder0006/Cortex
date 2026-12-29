package dev.cortex.app

import dev.cortex.data.Page
import java.text.BreakIterator

/** The part of a passage around its first match, short enough for a list. [marks] are places in [text]. */
data class Snippet(val text: String, val marks: List<IntRange>)

fun snippet(passage: String, marks: List<IntRange>, before: Int = 60, length: Int = 280): Snippet {
    val first = marks.minOfOrNull { it.first } ?: 0
    var start = 0
    if (first > before) {
        // Starts with a whole word.
        val space = passage.indexOf(' ', first - before)
        start = if (space in 0 until first) space + 1 else first
    }
    var end = (start + length).coerceAtMost(passage.length)
    if (end < passage.length) end = passage.lastIndexOf(' ', end).takeIf { it > first } ?: end
    val lead = if (start > 0) "…" else ""
    val shift = lead.length - start
    val text = lead + passage.substring(start, end).replace('\n', ' ').trimEnd() + if (end < passage.length) "…" else ""
    return Snippet(text, marks.filter { it.first >= start && it.last < end }.map { it.first + shift..it.last + shift })
}

/** The sentence of a passage with the most matches. It is what gets marked in the document. */
fun bestSentence(passage: String, marks: List<IntRange>): IntRange {
    val sentences = BreakIterator.getSentenceInstance().apply { setText(joinLines(passage)) }
    var best = passage.indices
    var most = -1
    var start = sentences.first()
    while (true) {
        val end = sentences.next()
        if (end == BreakIterator.DONE) break
        val matches = marks.count { it.first in start until end }
        if (matches > most && passage.substring(start, end).isNotBlank()) {
            most = matches
            best = start until end
        }
        start = end
    }
    while (!best.isEmpty() && passage[best.last].isWhitespace()) best = best.first until best.last
    while (!best.isEmpty() && passage[best.first].isWhitespace()) best = best.first + 1..best.last
    return best
}

private val LINE_END = Regex("(?<!\n)\n(?!\n)")

/** A single line break becomes a space, so all places stay the same. Empty lines still separate paragraphs. */
fun joinLines(text: String) = text.replace(LINE_END, " ")

/**
 * PDFs break lines where the paper ends, which looks torn on a phone. Only lines that are about as long as the others are
 * joined, so headings, lists and tables keep theirs. All places in the text stay the same.
 */
fun joinPrintedLines(text: String): String {
    // Not the longest one: where a split word was put together again, two lines have become one.
    val lengths = text.lineSequence().map { it.length }.filter { it > 0 }.sorted().toList()
    if (lengths.isEmpty()) return text
    val full = lengths[(lengths.size - 1) * 9 / 10] * 6 / 10
    val result = StringBuilder(text)
    var lineStart = 0
    for (i in text.indices) {
        if (text[i] != '\n') continue
        val next = text.getOrNull(i + 1)
        if (i - lineStart >= full && i > lineStart && next != null && next != '\n') result[i] = ' '
        lineStart = i + 1
    }
    return result.toString()
}

/** One line of the list that shows a document. @param page starts at 1 */
sealed interface Part {
    val page: Int

    data class PageNumber(override val page: Int) : Part

    /** Why a page has no text, or may have a wrong one. @param state a name of `PageState` in the parser */
    data class PageNote(override val page: Int, val state: String) : Part

    /** @param start position in the whole document, @param gap if a new paragraph follows */
    data class Block(override val page: Int, val start: Int, val text: String, val gap: Boolean) : Part
}

/** Cuts the pages into parts of at most [longest] letters, so that a long text does not have to be measured at once. */
fun partsOf(pages: List<Page>, longest: Int = 800): List<Part> = buildList {
    var pageStart = 0
    pages.forEachIndexed { i, page ->
        val number = i + 1
        if (pages.size > 1) add(Part.PageNumber(number))
        if (page.state in setOf("SCAN", "UNREADABLE", "DAMAGED", "RECOGNIZED")) add(Part.PageNote(number, page.state))
        var at = 0
        while (at < page.text.length) {
            val end = cut(page.text, at, longest)
            val text = page.text.substring(at, end)
            // Empty lines at the end are shown as space, and the ones at the beginning belong to the part before.
            if (text.isNotBlank()) add(Part.Block(number, pageStart + at, text.trimEnd(), text.endsWith("\n\n") || end == page.text.length))
            at = end
        }
        pageStart += page.text.length
    }
}

private fun cut(text: String, start: Int, longest: Int): Int {
    if (text.length - start <= longest) return text.length
    val limit = start + longest
    for (border in listOf("\n\n", "\n", " ")) {
        val at = text.lastIndexOf(border, limit - border.length)
        if (at > start) return at + border.length
    }
    return if (text[limit - 1].isHighSurrogate()) limit - 1 else limit
}
