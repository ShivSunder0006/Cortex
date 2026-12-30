package dev.cortex.indexing

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.cortex.data.DocumentKind
import dev.cortex.packs.InstalledPack
import dev.cortex.packs.Pack
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** Imports scanned documents. Needs the files of the reader pack in /data/local/tmp/cortex/reader/m. */
@RunWith(AndroidJUnit4::class)
class ReaderTest {
    private val context: Context = InstrumentationRegistry.getInstrumentation().targetContext
    private val folder = File(context.cacheDir, "reader-test")
    private val names = mapOf(
        "lines" to "det.ncnn.param", "lines-weights" to "det.ncnn.bin", "en" to "en.ncnn.param", "en-weights" to "en.ncnn.bin", "en-letters" to "en.txt",
        "hi" to "hi.ncnn.param", "hi-weights" to "hi.ncnn.bin", "hi-letters" to "hi.txt",
    )
    private lateinit var files: Map<String, File>
    private val pack = Pack("reader", 1, "", "", 0, 0, 1, 0, emptyList(), "")

    @Before
    fun copyModels() {
        val source = File("/data/local/tmp/cortex/reader/m")
        assumeTrue("No models on this phone", names.values.all { File(source, it).canRead() })
        folder.mkdirs()
        files = names.mapValues { (_, name) -> File(source, name).copyTo(File(folder, name), overwrite = true) }
    }

    @After
    fun clear() {
        folder.deleteRecursively()
    }

    /** Without the page numbers and page breaks: state, who read it, and the start of the text. */
    private fun import(files: Map<String, File>): List<Pair<String, String>> = runBlocking {
        val file = File(context.cacheDir, "reader.db")
        SQLiteDatabase.deleteDatabase(file)
        File("${file.path}-files").deleteRecursively()
        val indexing = Indexing(context, file, { null }, { null }) { InstalledPack(pack, files, 0) }
        val database = indexing.database
        database.jobs.enqueue("scan", DocumentKind.PDF, 5, "scan", database.jobs.newFile().apply { writeScan(this, 3) })
        assertTrue(indexing.indexer.run())
        assertEquals("Nothing has failed", emptyList<Any>(), database.jobs.list())
        val found = database.search.find("kiln").size
        val pages = database.library.pages(database.library.documents().single().id)
        assertEquals(pages.any { it.state == "RECOGNIZED" }, found > 0)
        database.close()
        pages.map { it.state to it.readBy }
    }

    @Test
    fun aScanIsFoundByItsWords() {
        assertEquals(List(3) { "RECOGNIZED" to "ppocrv5-mobile" }, import(files))
    }

    @Test
    fun aScanFromBeforeThePackIsReadLater() = runBlocking {
        val file = File(context.cacheDir, "reader.db")
        SQLiteDatabase.deleteDatabase(file)
        File("${file.path}-files").deleteRecursively()
        var installed: InstalledPack? = null
        val indexing = Indexing(context, file, { null }, { null }) { installed }
        val database = indexing.database
        database.jobs.enqueue("scan", DocumentKind.PDF, 5, "scan", database.jobs.newFile().apply { writeScan(this, 1) })
        assertTrue(indexing.indexer.run())
        val before = database.library.documents().single()
        assertEquals(1, before.pagesWithoutText)
        installed = InstalledPack(pack, files, 0)
        database.jobs.readPicturesAgain()
        assertTrue(indexing.indexer.run())
        assertEquals(before.copy(pagesWithoutText = 0), database.library.documents().single())
        assertEquals(before.id, database.search.find("kiln").first().documentId)
        database.close()
    }

    @Test
    fun onlyTheTurnedPageIsReadAgain() = runBlocking {
        val file = File(context.cacheDir, "reader.db")
        SQLiteDatabase.deleteDatabase(file)
        File("${file.path}-files").deleteRecursively()
        var installed: InstalledPack? = InstalledPack(pack, files, 0)
        val turned = mutableListOf<Boolean>()
        val indexing = Indexing(context, file, { null }, { null }) { installed }
        val watching = launch(Dispatchers.Default, CoroutineStart.UNDISPATCHED) { indexing.events.collect { if (it is IndexingEvent.Turned) turned += it.complete } }
        val database = indexing.database
        val library = database.library
        database.jobs.enqueue("scan", DocumentKind.PDF, 5, "scan", database.jobs.newFile().apply { writeScan(this, 3) })
        assertTrue(indexing.indexer.run())
        val id = library.documents().single().id
        val good = library.pages(id)
        suspend fun turn(quarters: Int) {
            database.jobs.turn(id, 2, quarters)
            assertTrue(indexing.indexer.run())
            assertEquals(emptyList<Any>(), database.jobs.list())
        }
        turn(2)
        val wrong = library.pages(id)
        assertEquals("The others did not change", listOf(good[0], good[2]), listOf(wrong[0], wrong[2]))
        assertTrue("Upside down it is nonsense", "kiln" !in wrong[1].text)
        turn(-1)
        assertEquals(good, library.pages(id))
        installed = null
        turn(2)
        assertEquals("Without a reader the old text stays", good, library.pages(id))
        withTimeout(5_000) { while (turned.size < 3) delay(50) }
        watching.cancel()
        assertEquals(listOf(true, true, false), turned)
        database.close()
    }

    /** This one loads, but finds nothing to give back, which ends the process at the first page. */
    private fun crashing() = files + ("lines" to File(folder, "crash").apply { writeText("7767517\n1 1\nInput in0 0 1 in0\n") })

    @Test
    fun aReaderThatCrashesCostsNoDocument() {
        assertEquals(List(3) { "SCAN" to "pdf" }, import(crashing()))
    }

    @Test
    fun theCheckOfThePack() {
        val millis = runBlocking { ReaderCheck(context).run(pack, files) }
        Log.i("CortexReaderTest", "A page takes $millis ms")
        assertTrue(millis in 1..30_000)
        for (bad in listOf(crashing(), files - "hi")) {
            assertThrows(IllegalStateException::class.java) { runBlocking { ReaderCheck(context).run(pack, bad) } }
        }
        assertEquals("No files are left", 0, context.cacheDir.listFiles { f -> f.name.startsWith("reader-check") }!!.size)
    }
}
