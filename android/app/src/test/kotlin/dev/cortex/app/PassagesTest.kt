package dev.cortex.app

import dev.cortex.data.Page
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PassagesTest {
    private fun find(text: String, word: String) = text.indexOf(word).let { it until it + word.length }

    @Test
    fun `a snippet begins shortly before the first match and keeps its marks`() {
        val passage = "one two three ".repeat(40) + "the kiln\nis hot " + "four five six ".repeat(40)
        val snippet = snippet(passage, listOf(find(passage, "kiln"), find(passage, "hot")))
        assertEquals(listOf("kiln", "hot"), snippet.marks.map(snippet.text::substring))
        assertTrue(snippet.text, snippet.text.startsWith("…") && snippet.text.endsWith("…") && snippet.text.length <= 285)
        assertTrue("Whole words", snippet.text.drop(1).startsWith("one ") || snippet.text.drop(1).startsWith("t"))
        assertTrue('\n' !in snippet.text)
    }

    @Test
    fun `short passages and passages without marks stay whole`() {
        assertEquals(Snippet("Short.", emptyList()), snippet("Short.", emptyList()))
        val long = "x".repeat(1000)
        assertEquals("Without spaces it begins at the match", "…" + "x".repeat(100), snippet(long, listOf(900..950)).text)
    }

    @Test
    fun `the sentence with the most matches is marked`() {
        val text = "The kiln is old. Fire the kiln slowly.  Then wait."
        val marks = listOf(4..7, find(text, "Fire"), 26..29)
        assertEquals("Fire the kiln slowly.", text.substring(bestSentence(text, marks)))
        assertEquals("The kiln is old.", text.substring(bestSentence(text, emptyList())))
        val torn = "First.\n\nFire the\nkiln slowly. Wait."
        assertEquals("Fire the\nkiln slowly.", torn.substring(bestSentence(torn, listOf(find(torn, "kiln")))))
        assertTrue(bestSentence("", emptyList()).isEmpty())
        assertTrue(bestSentence("  \n", emptyList()).isEmpty())
    }

    @Test
    fun `only full lines of a page are joined`() {
        val page = "Heading\nThis line goes on in the next one and\nthis one is long too, and then it\nends.\n\n- a\n- b\nThe last line of the page is long too\n"
        val joined = joinPrintedLines(page)
        assertEquals("Heading\nThis line goes on in the next one and this one is long too, and then it ends.\n\n- a\n- b\nThe last line of the page is long too\n", joined)
        val line = "x".repeat(60)
        val withLongLine = (List(20) { line } + "y".repeat(130)).joinToString("\n")
        assertEquals("One line of double length changes nothing", withLongLine.replace('\n', ' '), joinPrintedLines(withLongLine))
        assertEquals("", joinPrintedLines(""))
        assertEquals("\n\n", joinPrintedLines("\n\n"))
    }

    @Test
    fun `parts know their place in the document`() {
        val long = "🔥".repeat(1000)
        val pages = listOf(
            Page("First.\n\nSecond line\nthird.\n\n"), Page("", state = "SCAN"), Page("a b ".repeat(1000)), Page(long), Page("End."),
        )
        val whole = pages.joinToString("") { it.text }
        val parts = partsOf(pages, longest = 101)
        assertEquals(listOf(1, 2, 3, 4, 5), parts.filterIsInstance<Part.PageNumber>().map { it.page })
        assertEquals(listOf(Part.PageNote(2, "SCAN")), parts.filterIsInstance<Part.PageNote>())
        val blocks = parts.filterIsInstance<Part.Block>()
        blocks.forEach {
            assertEquals(it.text, whole.substring(it.start, it.start + it.text.length))
            assertTrue(it.text.length <= 101 && !it.text.first().isLowSurrogate() && !it.text.last().isHighSurrogate())
        }
        assertEquals("Nothing is lost", whole.filterNot { it.isWhitespace() }, blocks.joinToString("") { it.text }.filterNot { it.isWhitespace() })
        assertEquals(1, partsOf(listOf(Page("One."))).size)
        assertTrue(partsOf(listOf(Page("\n\n"))).isEmpty())
    }

    @Test
    fun `a page read from a picture says so and keeps its text`() {
        val parts = partsOf(listOf(Page("Kiln.", "ppocrv5-mobile", "RECOGNIZED")))
        assertEquals(listOf(Part.PageNote(1, "RECOGNIZED"), Part.Block(1, 0, "Kiln.", true)), parts)
    }
}
