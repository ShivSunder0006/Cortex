package dev.cortex.indexing

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.cortex.packs.InstalledPack
import dev.cortex.packs.Pack
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** Search by meaning and answers with the real models. Push them first with `scripts/push_test_models.py`, or it is skipped. */
@RunWith(AndroidJUnit4::class)
class CoreTest {
    private val context: Context = InstrumentationRegistry.getInstrumentation().targetContext
    private val folder = File("/data/local/tmp/cortex")
    private val files = mapOf("search" to "granite-q4.gguf", "answer" to "cortex-answer-q6-shared.gguf", "answer-head" to "span_head.safetensors")
        .mapValues { File(folder, it.value) }
    private var core: InstalledPack? = null
    private lateinit var indexing: Indexing

    private fun installed(version: Int = 1, files: Map<String, File> = this.files, space: String = "test-space") =
        InstalledPack(Pack("core", version, "", space, 384, 1, 1, 0, emptyList(), ""), files, 0)

    @Before
    fun open() {
        assumeTrue("The Core models are not on this device", files.values.all(File::canRead))
        val file = File(context.cacheDir, "core.db")
        SQLiteDatabase.deleteDatabase(file)
        File("${file.path}-files").deleteRecursively()
        indexing = Indexing(context, file, { null }, core = { core })
    }

    @After
    fun close() {
        if (!::indexing.isInitialized) return
        runBlocking { indexing.models.close() }
        indexing.database.close()
    }

    private suspend fun note(text: String) {
        indexing.importer.note(text)
        assertTrue(indexing.indexer.run())
    }

    private val kiln = "Kiln log\n\nThe stoneware batch was fired at 1,240 degrees for fifteen minutes. Ana opened the door on Friday."

    /** A question without a single word of the passage. */
    private val meaning = "pottery oven temperature"

    @Test
    fun coreCanComeAndGo() = runBlocking {
        note(kiln)
        note("Garden\n\nThe tomatoes need water twice a week.")
        val question = "How hot was the kiln for stoneware?"
        val hits = indexing.answers.find(question)
        assertEquals("Kiln log", hits.first().title)
        assertEquals(emptyList<Any>(), indexing.answers.answer(question, hits))
        assertEquals(emptyList<Any>(), indexing.answers.find(meaning))

        // The documents that are already here get their vectors.
        core = installed()
        assertTrue(indexing.indexer.run())
        assertEquals("Kiln log", indexing.answers.find(meaning).first().title)
        val answer = indexing.answers.answer(question, indexing.answers.find(question)).first()
        assertTrue(answer.text, "1,240" in answer.text)
        assertEquals(answer.text, indexing.database.library.text(answer.hit.documentId).substring(answer.place!!))
        assertEquals(emptyList<Any>(), indexing.answers.answer("Who won the election in France?", indexing.answers.find("Who won the election in France?")))

        core = null
        assertEquals(emptyList<Any>(), indexing.answers.find(meaning))
        assertEquals("Kiln log", indexing.answers.find(question).first().title)
    }

    @Test
    fun aBrokenModelLeavesTheKeywords() = runBlocking {
        val broken = File(context.cacheDir, "broken.gguf").apply { writeText("GGUF, but nothing else") }
        core = installed(files = files + ("search" to broken))
        note(kiln)
        assertEquals(IndexerState.Idle, indexing.indexer.state.value)
        assertEquals("Kiln log", indexing.answers.find("stoneware").single().title)
        assertNull(indexing.models.active())
        // A new version gets its chance.
        core = installed(version = 2)
        assertTrue(indexing.indexer.run())
        assertEquals("Kiln log", indexing.answers.find(meaning).single().title)
        broken.delete()
        Unit
    }

    @Test
    fun preparingStopsForNewImportsAndGoesOn() = runBlocking {
        note(LongPdf.words(3, 15_000))
        val passages = indexing.database.counts().getValue("chunk")
        core = installed()
        val work = async { indexing.indexer.run() }
        indexing.indexer.state.first { it is IndexerState.Preparing && it.left < passages }
        work.cancelAndJoin()
        val left = indexing.database.library.waitingForVectors(indexing.models.space())
        assertTrue("$left of $passages", left in 1 until passages.toInt())

        // The new note is found while the vectors of the long text are still being made.
        val more = async { indexing.indexer.run() }
        indexing.importer.note(kiln)
        indexing.indexer.state.first { indexing.database.jobs.list().isEmpty() }
        assertEquals("Kiln log", indexing.database.search.find("stoneware").single().title)
        assertTrue(more.await())
        assertEquals(0, indexing.database.library.waitingForVectors(indexing.models.space()))
        assertEquals("Kiln log", indexing.answers.find(meaning).first().title)
    }
}
