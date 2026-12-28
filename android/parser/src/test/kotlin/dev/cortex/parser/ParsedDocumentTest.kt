package dev.cortex.parser

import dev.cortex.retrieval.TextCleaner
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.IOException

class ParsedDocumentTest {
    private fun text(text: String) = ParsedPage(text, PageState.TEXT)

    @Test
    fun `joined pages are a clean document`() {
        val pages = cleanPages(
            listOf(text("\n One  sentence that goes"), text("on. \r\n"), ParsedPage("", PageState.SCAN), text("Next.\n\n\n"), text(" \n")),
            FileKind.TEXT,
        )
        assertEquals(listOf(" One sentence that goes\n", "on.\n\n", "", "Next.", ""), pages.map(ParsedPage::text))
        assertEquals(PageState.EMPTY, pages.last().state)
        val document = pages.joinToString("") { it.text }
        assertEquals(document, TextCleaner.clean(document))
    }

    @Test
    fun `words split at the end of a line are joined`() {
        fun joined(vararg pages: String) = cleanPages(pages.map(::text), FileKind.PDF).joinToString("") { it.text }
        assertEquals("A representation of it", joined("A representa-\ntion of it"))
        assertEquals("A fine-tuned model is fine-tuned", joined("A fine-\ntuned model is fine-tuned"))
        assertEquals("Anglo-\nAmerican, 3-\n4, -\nx", joined("Anglo-\nAmerican, 3-\n4, -\nx"))
        for (split in listOf("state-\nof-the-art", "state-of-\nthe-art", "state-of-the-\nart")) {
            assertEquals("state-of-the-art", joined(split))
        }
        val list = listOf(text("a repre-\nsent"))
        assertEquals("Text files are left alone", list, cleanPages(list, FileKind.TEXT))
    }

    @Test
    fun `encodings are recognised`() {
        val text = "Grüße, 5 € für Tee – हिन्दी"
        for (charset in listOf(Charsets.UTF_8, Charsets.UTF_16LE, Charsets.UTF_16BE)) {
            assertEquals(charset.name(), text, PlainText.decode(text.toByteArray(charset)))
            assertEquals("${charset.name()} with mark", text, PlainText.decode("\uFEFF$text".toByteArray(charset)))
        }
        assertEquals("Grüße, 5 €", PlainText.decode("Grüße, 5 €".toByteArray(charset("windows-1252"))))
        assertEquals("a", PlainText.decode("a".toByteArray()))
    }

    @Test
    fun `pictures and programs are not text`() {
        assertNull(PlainText.decode(ByteArray(3000) { (it * 37 % 251).toByte() }))
        assertNull(PlainText.decode(ByteArray(3000)))
    }

    private fun frames(write: DataOutputStream.() -> Unit) =
        readFrames(ByteArrayOutputStream().also { DataOutputStream(it).write() }.toByteArray().inputStream()) {}

    @Test
    fun `frames survive the way`() {
        val pages = listOf(text("हिन्दी 🔥"), ParsedPage("", PageState.DAMAGED), text(""))
        val bytes = ByteArrayOutputStream()
        FrameWriter(bytes).apply { pages.forEach(::page) }.done()
        val received = mutableListOf<ParsedPage>()
        assertNull(readFrames(bytes.toByteArray().inputStream(), received::add))
        assertEquals(pages, received)
        for (reason in ParseFailure.entries) {
            bytes.reset()
            FrameWriter(bytes).failure(reason)
            assertEquals(reason, readFrames(bytes.toByteArray().inputStream()) {})
        }
    }

    @Test
    fun `invented frames are refused`() {
        val bad = listOf<DataOutputStream.() -> Unit>(
            {},
            { writeByte(9) },
            { writeByte(1); writeByte(77); writeInt(0) },
            { writeByte(1); writeByte(0); writeInt(-1) },
            { writeByte(1); writeByte(0); writeInt(Int.MAX_VALUE) },
            { writeByte(1); writeByte(0); writeInt(50_000_000); writeByte(1) },
            { writeByte(3); writeByte(200) },
            { repeat(Limits.PAGES + 1) { writeByte(1); writeByte(1); writeInt(0) }; writeByte(2) },
        )
        for (write in bad) assertThrows(IOException::class.java) { frames(write) }
    }
}
