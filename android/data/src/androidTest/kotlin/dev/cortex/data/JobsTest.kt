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
