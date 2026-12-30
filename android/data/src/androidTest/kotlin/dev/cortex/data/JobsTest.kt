package dev.cortex.data

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class JobsTest {
    private fun Jobs.put(content: String): Enqueued =
        enqueue("Title", DocumentKind.TEXT, 5, "hash-$content", newFile().apply { writeText(content) })

    private fun files(database: CortexDatabase) = database.jobs.file("x").parentFile!!.list()!!.sorted()

    @Test
    fun theSameContentIsImportedOnce() = CortexDatabase.open(emptyFile()).use { database ->
        val jobs = database.jobs
        val first = jobs.put("glaze") as Enqueued.New
        assertEquals(Enqueued.Waiting(first.jobId), jobs.put("glaze"))
        jobs.failed(first.jobId, "TIMEOUT")
        assertNull(jobs.next())
        assertEquals("Importing it again tries again", Enqueued.Waiting(first.jobId), jobs.put("glaze"))
        assertNull(jobs.next()!!.failure)
        assertEquals(listOf("hash-glaze"), files(database))

        val new = NewDocument("Title", DocumentKind.TEXT, 5, "hash-glaze", listOf(Page("glaze")))
        val id = jobs.finish(first.jobId, new, whole("glaze"))!!
        assertNull("It is finished only once", jobs.finish(first.jobId, new, whole("glaze")))
        assertEquals(Enqueued.InLibrary(id), jobs.put("glaze"))
        assertEquals("glaze", database.library.originalFile(id).readText())
        assertEquals(listOf("hash-glaze"), files(database))
        assertEquals(emptyList<IndexJob>(), jobs.list())
    }

    /** A PDF whose second page is a picture, already in the library. */
    private fun scan(database: CortexDatabase, content: String = "scan"): Long {
        val job = database.jobs.enqueue(content, DocumentKind.PDF, 5, content, database.jobs.newFile().apply { writeText(content) }) as Enqueued.New
        val pages = listOf(Page("glaze ", "pdf"), Page("", "pdf", "SCAN"))
        return database.jobs.finish(job.jobId, NewDocument(content, DocumentKind.PDF, 5, content, pages), whole("glaze "))!!
    }

    @Test
    fun aPictureIsReadAgain() = CortexDatabase.open(emptyFile()).use { database ->
        val jobs = database.jobs
        val id = scan(database)
        val later = scan(database, "later")
        val note = NewDocument("Note", DocumentKind.NOTE, 5, "note", listOf(Page("clay")))
        database.library.add(note, whole("clay"))
        jobs.readPicturesAgain()
        jobs.readPicturesAgain()
        assertEquals("Only PDFs with pictures, and only once", listOf("scan", "later"), jobs.list().map { it.title })
        assertEquals("The old version is still there", 1, database.search.find("glaze").count { it.documentId == id })

        val better = listOf(Page("glaze ", "pdf"), Page("kiln", "ppocrv5-mobile", "RECOGNIZED"))
        val again = jobs.finish(jobs.next()!!.id, NewDocument("scan", DocumentKind.PDF, 5, "scan", better), whole("glaze kiln"))
        assertEquals("It keeps its number", id, again)
        assertEquals(better, database.library.pages(id))
        assertEquals(listOf("SCAN", "RECOGNIZED", null), listOf(database.library.pageState(later, 2), database.library.pageState(id, 2), database.library.pageState(id, 3)))
        assertEquals(listOf(id), database.search.find("kiln").map { it.documentId })
        assertEquals("Nothing is there twice", 1, database.search.find("glaze").count { it.documentId == id })
        assertEquals("scan", database.library.originalFile(id).readText())
        assertEquals(3, database.library.documents().size)
    }

    @Test
    fun aDocumentSurvivesWhenReadingItAgainEndsEarly() = CortexDatabase.open(emptyFile()).use { database ->
        val jobs = database.jobs
        val id = scan(database)
        for (end in listOf<(Long) -> Unit>({ jobs.failed(it, "CRASHED") }, { jobs.remove(it) })) {
            jobs.readPicturesAgain()
            val job = jobs.next()!!.id
            jobs.addPages(job, 0, listOf("glaze " to "TEXT"))
            end(job)
            assertEquals(emptyList<IndexJob>(), jobs.list())
            assertEquals("scan", database.library.originalFile(id).readText())
            assertEquals(1, database.search.find("glaze").size)
        }
        jobs.readPicturesAgain()
        val job = jobs.next()!!.id
        jobs.addPages(job, 0, listOf("glaze " to "TEXT"))
        database.library.delete(id)
        assertEquals("Deleted while it waited", emptyList<IndexJob>(), jobs.list())
        assertFalse(jobs.addPages(job, 1, listOf("" to "SCAN")))
        assertTrue(files(database).isEmpty())
    }

    @Test
    fun aTurnedPageIsReadAgain() = CortexDatabase.open(emptyFile()).use { database ->
        val jobs = database.jobs
        val id = scan(database)
        val old = database.library.pages(id)
        jobs.turn(id, 2, 1)
        val first = jobs.next()!!
        assertTrue(first.onlyTurned)
        assertEquals("The other pages are known", old.map { it.text to it.state }, jobs.pages(first.id))
        jobs.turn(id, 2, 3)
        val job = jobs.next()!!.id
        assertFalse("The first one was replaced", jobs.turned(first.id, 2, null))
        assertEquals(mapOf(2 to PageTurn(3, true)), jobs.turns("scan"))
        assertTrue(jobs.turned(job, 2, "kiln" to "RECOGNIZED"))
        assertEquals(listOf("glaze " to "TEXT", "kiln" to "RECOGNIZED"), jobs.pages(job))
        val better = listOf(Page("glaze ", "pdf"), Page("kiln", "ppocrv5-mobile", "RECOGNIZED"))
        assertEquals(id, jobs.finish(job, NewDocument("scan", DocumentKind.PDF, 5, "scan", better), whole("glaze kiln")))
        assertEquals("Kept for the next time", mapOf(2 to PageTurn(3, false)), jobs.turns("scan"))

        jobs.turn(id, 2, 0)
        jobs.failed(jobs.next()!!.id, "DAMAGED")
        assertEquals(better, database.library.pages(id))
        assertEquals("Nothing waits", emptyMap<Int, PageTurn>(), jobs.turns("scan"))

        jobs.turn(id, 2, 0)
        database.library.delete(id)
        assertEquals(emptyMap<Int, PageTurn>(), jobs.turns("scan"))
        assertEquals(emptyList<IndexJob>(), jobs.list())
    }

    @Test
    fun aNewReaderReadsAllPagesAndNotOnlyTheTurnedOnes() = CortexDatabase.open(emptyFile()).use { database ->
        val jobs = database.jobs
        val id = scan(database)
        jobs.turn(id, 2, 1)
        jobs.readPicturesAgain()
        assertFalse(jobs.list().single().onlyTurned)
        assertEquals(0, jobs.pageCount(jobs.next()!!.id))
        jobs.turn(id, 2, 2)
        assertFalse("It still reads all", jobs.list().single().onlyTurned)
        assertEquals(mapOf(2 to PageTurn(2, true)), jobs.turns("scan"))
    }

    @Test
    fun pagesAndAttemptsSurviveARestart() {
        val file = emptyFile()
        val pages = List(3) { "page $it" to "TEXT" }
        val id = CortexDatabase.open(file).use { database ->
            (database.jobs.put("a") as Enqueued.New).jobId.also {
                database.jobs.started(it)
                database.jobs.addPages(it, 0, pages.take(2))
                database.jobs.started(it)
                database.jobs.newFile().writeText("half copied")
            }
        }
        CortexDatabase.open(file).use { database ->
            assertEquals("Files without a job are gone", listOf("hash-a"), files(database))
            assertEquals("Progress starts the count again", 1, database.jobs.next()!!.attempts)
            assertEquals(2, database.jobs.pageCount(id))
            database.jobs.addPages(id, 2, pages.drop(2))
            assertEquals(pages, database.jobs.pages(id))
        }
    }

    @Test
    fun aRemovedImportLeavesNothing() {
        val file = emptyFile()
        CortexDatabase.open(file).use { database ->
            val id = (database.jobs.put("qzvxkw content") as Enqueued.New).jobId
            database.jobs.addPages(id, 0, listOf("qzvxkw" to "TEXT"))
            database.jobs.remove(id)
            // The import may be running and notice it only now.
            database.jobs.addPages(id, 1, listOf("qzvxkw" to "TEXT"))
            assertEquals(emptyList<IndexJob>(), database.jobs.list())
            assertTrue(files(database).isEmpty())
            val left = file.parentFile!!.walk().filter { it.name.startsWith(file.name) && it.isFile }
            for (one in left) assertFalse(one.name, "qzvxkw" in String(one.readBytes(), Charsets.ISO_8859_1))
        }
    }
}
