package dev.cortex.data

import androidx.test.ext.junit.runners.AndroidJUnit4
import dev.cortex.retrieval.Chunk
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

@RunWith(AndroidJUnit4::class)
class LibraryTest {
    private lateinit var database: CortexDatabase

    @Before
    fun open() {
        database = CortexDatabase.open(emptyFile())
    }

    @After
    fun close() = database.close()

    private fun axis(i: Int) = FloatArray(8) { if (it == i) 1f else 0f }

    private fun rows(table: String) = database.read { it.long("SELECT count(*) FROM $table") }

    @Test
    fun extensionIsLoaded() = assertTrue(database.versions(), database.versions().contains("sqlite-vec v0.1.9"))

    @Test
    fun hitsKnowTheirPlace() {
        val pages = listOf("First page.\n\n", "🔥 Second page.\n\n", "", "Glaze here.")
        val text = pages.joinToString("")
        val start = text.indexOf("Glaze")
        val chunks = listOf(Chunk(0, 11, "First page.", ""), Chunk(start, text.length, "Glaze here.", "Kiln"))
        val new = NewDocument("Log", DocumentKind.PDF, 7, "hash", pages.map { Page(it, "pdf") })
        val id = database.library.add(new, chunks)
        val hit = database.search.find("glaze").single()
        assertEquals(SearchHit(2, id, "Log", DocumentKind.PDF, 7, 4, start, "Kiln", "Glaze here.", 1.0 / 61), hit)
        assertEquals(text, database.library.text(id))
        assertEquals(1, database.search.find("first").single().page)
        assertEquals("Titles are searched", 2, database.search.find("log").size)
        assertEquals("Headings are searched", 1, database.search.find("kiln").size)
    }

    @Test
    fun documentsArePagesAndPlaces() {
        val pages = listOf(Page("🔥 One.\n\n"), Page("", "pdf", "SCAN"), Page("Two."))
        val pdf = database.library.add(NewDocument("Log", DocumentKind.PDF, 7, "1", pages), emptyList())
        val note = database.library.add(document("n").copy(kind = DocumentKind.NOTE, capturedAt = 9), whole("n"))
        val library = database.library
        assertEquals(listOf(note, pdf), library.documents().map { it.id })
        assertEquals(DocumentInfo(pdf, "Log", DocumentKind.PDF, 7, 3, 1), library.documents(setOf(DocumentKind.PDF)).single())
        assertEquals(listOf(note), library.recentlyAdded(1).map { it.id })
        assertEquals(pages, library.pages(pdf))
        val second = pages[0].text.length
        assertEquals("Like the page of a passage", listOf(1, 1, 3, 3), listOf(0, second - 1, second, second + 3).map { library.pageAt(pdf, it) })
        val before = database.changes.value
        library.delete(pdf)
        assertTrue(database.changes.value > before)
        assertNull(library.document(pdf))
    }

    @Test
    fun matchingWordsAreMarked() {
        val text = "🔥 The fired kiln, the firing log and STX\u0004."
        val id = database.library.add(document("a").copy(title = "Firing", pages = listOf(Page(text))), listOf(Chunk(0, text.length, text, "Fire")))
        val other = database.library.add(document("b"), whole("fire"))
        fun words(question: String): List<String> {
            val hits = database.search.find(question, filter = SearchFilter(documentId = id))
            assertEquals(listOf(id), hits.map { it.documentId })
            return database.search.matches(question, hits).values.single().map(text::substring)
        }
        assertEquals("Other forms of a word, and not the common ones", listOf("fired", "firing"), words("the fire"))
        assertEquals("Only common words", listOf("The", "the"), words("the"))
        assertEquals(1, database.search.find("fire", filter = SearchFilter(documentId = other)).size)
    }

    @Test
    fun theSameContentIsSavedOnce() {
        val id = database.library.add(document("a"), whole("a"))
        assertEquals(id, database.library.findByHash("/a"))
        assertNull(database.library.findByHash("/b"))
        assertThrows(Exception::class.java) { database.library.add(document("a"), whole("a")) }
        assertEquals("A failed import leaves nothing", listOf(1L, 1L, 1L), listOf("document", "page", "chunk").map(::rows))
    }

    @Test
    fun hostileInputDoesNotBreakTheQuery() {
        database.library.add(document("a"), whole("a"))
        for (input in listOf("", "\"", "a* OR (", "'; DROP TABLE chunk; --", "NEAR(", "👍", "\uFE0F", "\u0000", "\uD800")) {
            database.search.find(input)
        }
        assertEquals(1L, rows("chunk"))
    }

    @Test
    fun deleteRemovesAllRowsAndNumbersAreNotUsedAgain() {
        val spaces = listOf("one", "two").map { database.library.vectorSpace(it, 8) }
        val first = database.library.add(document("glaze"), whole("glaze"))
        val second = database.library.add(document("bread"), whole("bread"))
        spaces.forEach { database.library.addVectors(it, mapOf(1L to axis(0), 2L to axis(1))) }
        database.library.delete(second)
        // `chunk_fts_docsize` has one row for each text in the keyword index.
        val tables = listOf("document", "page", "chunk", "chunk_fts_docsize") + spaces.map(VectorSpace::table)
        assertEquals(tables.map { 1L }, tables.map(::rows))
        assertEquals(emptyList<SearchHit>(), database.search.find("bread"))
        assertEquals(listOf(first), database.search.find("bread", spaces[0], axis(1)).map(SearchHit::documentId))

        val third = database.library.add(document("bread"), whole("bread"))
        assertTrue(third > second)
        assertEquals(3L, database.search.find("bread").single().chunkId)
        // The keyword index checks itself against the chunks.
        database.write { it.run("INSERT INTO chunk_fts(chunk_fts, rank) VALUES ('integrity-check', 1)") }
    }

    @Test
    fun vectorsCanComeLateAndTwice() {
        val space = database.library.vectorSpace("model", 8)
        assertEquals(space, database.library.vectorSpace("model", 8))
        assertThrows(IllegalStateException::class.java) { database.library.vectorSpace("model", 9) }
        database.library.add(document("a"), whole("a"))
        database.library.addVectors(space, mapOf(1L to axis(0), 99L to axis(1)))
        database.library.addVectors(space, mapOf(1L to axis(2)))
        assertEquals("No vector for a chunk that does not exist", 1L, rows(space.table))
        assertNotNull(database.search.find("", space, axis(2)).single())
    }

    @Test
    fun vectorsAreMadeInOrderAndOnlyOnce() {
        val library = database.library
        val first = library.add(document("one"), whole("one"))
        library.add(document("two"), whole("two"))
        assertEquals(2, library.waitingForVectors(null))
        val old = library.vectorSpace("old", 8)
        library.addVectors(old, mapOf(1L to axis(1)))
        val space = library.vectorSpace("new", 8)
        library.removeOtherSpaces(space)
        assertEquals(null, library.findVectorSpace("old"))
        assertEquals(space, library.findVectorSpace("new"))

        val changes = database.changes.value
        val waiting = library.withoutVectors(space, 1)
        assertEquals(listOf("one"), waiting.map { it.second })
        library.saveVectors(space, mapOf(waiting[0].first to axis(0)))
        assertEquals("Screens do not load again for this", changes, database.changes.value)
        assertEquals(listOf("two"), library.withoutVectors(space, 10).map { it.second })

        // Deleted while its vector was made, and one that did not work.
        val two = library.withoutVectors(space, 10).single().first
        library.add(document("three"), whole("three"))
        val three = library.withoutVectors(space, 10).last().first
        library.delete(2)
        library.saveVectors(space, linkedMapOf(two to axis(1), three to null))
        assertEquals(0, library.waitingForVectors(space))
        assertEquals(1L, rows(space.table))
        assertEquals("one", database.search.passage(waiting[0].first)!!.text)
        library.delete(first)
        assertEquals(null, database.search.passage(waiting[0].first))
    }

    @Test
    fun searchDoesNotWaitForAnImport() {
        database.library.add(document("glaze"), whole("glaze"))
        val writing = CountDownLatch(1)
        val searched = CountDownLatch(1)
        val import = thread {
            database.write {
                writing.countDown()
                searched.await(10, TimeUnit.SECONDS)
            }
        }
        assertTrue(writing.await(10, TimeUnit.SECONDS))
        val hits = thread { if (database.search.find("glaze").size == 1) searched.countDown() }
        assertTrue(searched.await(5, TimeUnit.SECONDS))
        hits.join()
        import.join()
    }
}
