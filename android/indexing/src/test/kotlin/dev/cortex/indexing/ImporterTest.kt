package dev.cortex.indexing

import dev.cortex.data.DocumentKind
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ImporterTest {
    @Test
    fun `kinds come from the name, then from the type`() {
        assertEquals(DocumentKind.PDF, Importer.kindOf("A.b.PDF", null))
        assertEquals(DocumentKind.MARKDOWN, Importer.kindOf("notes.md", "application/octet-stream"))
        assertEquals(DocumentKind.MARKDOWN, Importer.kindOf("notes", "text/markdown"))
        assertEquals(DocumentKind.TEXT, Importer.kindOf("1234", "text/plain"))
        assertNull(Importer.kindOf("photo.jpg", "image/jpeg"))
        assertNull(Importer.kindOf("page.html", "text/html"))
    }

    @Test
    fun `titles are the first line that says something`() {
        assertEquals("Glaze log", Importer.titleOf("\n  \n## Glaze log\nText"))
        assertEquals("", Importer.titleOf(" \n "))
        val long = Importer.titleOf("word ".repeat(100))
        assertTrue(long.length <= 121 && long.endsWith("word…"))
        assertEquals(121, Importer.titleOf("x".repeat(500)).length)
    }
}
