package dev.cortex.indexing

import android.app.ActivityManager
import android.app.Service
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.database.sqlite.SQLiteDatabase
import android.net.Uri
import android.os.Binder
import android.os.IBinder
import android.os.Process
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.cortex.data.CortexDatabase
import dev.cortex.data.DocumentKind
import dev.cortex.data.Enqueued
import dev.cortex.data.SearchFilter
import dev.cortex.parser.ParseFailure
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.Random
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

private const val VICTIM = "victim.db"
private const val DOCUMENTS = 16

/** Only the import, on a database that the test filled before. */
class VictimService : Service() {
    override fun onBind(intent: Intent): IBinder {
        Thread { runBlocking { Indexing(applicationContext, File(cacheDir, VICTIM)) { null }.indexer.run() } }.start()
        return Binder()
    }
}

@RunWith(AndroidJUnit4::class)
class IndexingTest {
    private val context: Context = InstrumentationRegistry.getInstrumentation().targetContext

    private fun emptyFile(name: String) = File(context.cacheDir, name).also {
        SQLiteDatabase.deleteDatabase(it)
        File("${it.path}-files").deleteRecursively()
    }

    private fun indexing(name: String = "test.db", phone: PhoneState = PhoneState { null }) =
        Indexing(context, emptyFile(name), phone)

    private fun ImportResult.jobId() = ((this as ImportResult.Accepted).enqueued as Enqueued.New).jobId

    @Test
    fun aNoteIsFoundRightAway() = runBlocking {
        val indexing = indexing()
        val text = "# Glaze test\n\nThe copper glaze turned green at cone 6."
        indexing.importer.note(text).jobId()
        assertTrue(indexing.indexer.run())
        val hit = indexing.database.search.find("copper glaze").single()
        assertEquals("Glaze test", hit.title)
        assertEquals(DocumentKind.NOTE, hit.kind)
        assertEquals(text, hit.text)
        assertEquals(ImportResult.Accepted(Enqueued.InLibrary(hit.documentId)), indexing.importer.note(text))
        assertEquals(ImportResult.Empty, indexing.importer.note(" \n"))

        indexing.importer.sharedText("Clay shrinks when it dries.", "All about clay").jobId()
        assertTrue(indexing.indexer.run())
        val web = indexing.database.search.find("clay", filter = SearchFilter(kinds = setOf(DocumentKind.WEB))).single()
        assertEquals("All about clay", web.title)
        indexing.database.close()
    }

    @Test
    fun filesFromElsewhereAreRefused() = runBlocking {
        val indexing = indexing()
        val own = File(context.cacheDir, "private.txt").apply { writeText("secret") }
        assertEquals(ImportResult.Unreadable, indexing.importer.file(Uri.fromFile(own)))
        assertEquals(ImportResult.Unreadable, indexing.importer.file(Uri.parse("content://nobody.has.this/file.pdf")))
        own.delete()
        assertEquals(emptyList<Any>(), indexing.database.jobs.list())
        indexing.database.close()
    }

    @Test
    fun filesOfOtherApps() = runBlocking {
        val indexing = indexing()
        val folder = OtherApp.folder(context)
        File(folder, "Kiln manual.pdf").writeBytes(LongPdf.build(3))
        File(folder, "copy.pdf").writeBytes(LongPdf.build(3))
        File(folder, "log.md").writeText("# Glaze log")
        File(folder, "photo.jpg").writeText("x")
        File(folder, "empty.txt").writeText("")
        File(folder, "huge.txt").outputStream().use { out -> repeat(21) { out.write(ByteArray(1 shl 20) { 65 }) } }
        suspend fun import(name: String) = indexing.importer.file(OtherApp.uri(name))

        val job = import("Kiln manual.pdf").jobId()
        assertEquals(ImportResult.Accepted(Enqueued.Waiting(job)), import("copy.pdf"))
        import("log.md").jobId()
        assertEquals(ImportResult.Unsupported, import("photo.jpg"))
        assertEquals(ImportResult.Empty, import("empty.txt"))
        assertEquals(ImportResult.TooLarge, import("huge.txt"))
        assertEquals(ImportResult.Unreadable, import("missing.pdf"))
        assertEquals(ImportResult.Unreadable, import("rude.pdf"))
        assertEquals(
            listOf("Kiln manual" to OtherApp.CHANGED_AT, "log" to OtherApp.CHANGED_AT),
            indexing.database.jobs.list().map { it.title to it.capturedAt },
        )
        assertEquals("Refused files leave nothing", 2, File(context.cacheDir, "test.db-files").list()!!.size)
        assertTrue(indexing.indexer.run())
        assertEquals("Kiln manual", indexing.database.search.find("unique3").single().title)
        folder.deleteRecursively()
        indexing.database.close()
    }

    /** Puts a file into the queue as [Importer] does after copying it. */
    private fun CortexDatabase.put(name: String, bytes: ByteArray, kind: DocumentKind = DocumentKind.PDF) =
        jobs.enqueue(name, kind, 5, name, jobs.newFile().apply { writeBytes(bytes) })

    @Test
    fun aBadFileDoesNotStopTheOthers() = runBlocking {
        val indexing = indexing()
        val database = indexing.database
        database.put("broken", "%PDF-1.7\nnothing".toByteArray())
        database.put("again and again", LongPdf.build(3))
        val looping = database.jobs.list().last().id
        repeat(5) { database.jobs.started(looping) }
        database.put("good", LongPdf.build(3))
        assertTrue(indexing.indexer.run())
        assertEquals(
            listOf("broken" to ParseFailure.DAMAGED.name, "again and again" to ParseFailure.CRASHED.name),
            database.jobs.list().map { it.title to it.failure },
        )
        assertEquals(listOf(2), database.search.find("unique2").map { it.page })
        database.jobs.retry(looping)
        assertTrue(indexing.indexer.run())
        assertEquals(2, database.search.find("unique2").size)
        database.close()
    }

    @Test
    fun itWaitsWhenThePhoneNeedsABreak() = runBlocking {
        var checks = 0
        // Fine at the start, too hot after the first pages, then fine again.
        val indexing = indexing(phone = PhoneState { if (++checks in 2..3) PauseReason.HEAT else null })
        val database = indexing.database
        database.put("long", LongPdf.build(60))
        assertFalse(indexing.indexer.run())
        assertEquals(IndexerState.Paused(PauseReason.HEAT), indexing.indexer.state.value)
        val job = database.jobs.list().single()
        assertEquals("A break is not a failed attempt", 0, job.attempts)
        val saved = database.jobs.pageCount(job.id)
        assertTrue("$saved pages", saved in 1..59)
        assertFalse(indexing.indexer.run())
        assertTrue(indexing.indexer.run())
        assertEquals(IndexerState.Idle, indexing.indexer.state.value)
        assertEquals(listOf(60), database.search.find("unique60").map { it.page })
        database.close()
    }

    @Test
    fun anImportCanBeCancelledWhileItRuns() = runBlocking {
        val indexing = indexing()
        val database = indexing.database
        database.put("long", LongPdf.build(400))
        val running = async { indexing.indexer.run() }
        while (database.jobs.pageCount(database.jobs.list().single().id) == 0) delay(20)
        database.jobs.remove(database.jobs.list().single().id)
        val removed = System.nanoTime()
        assertTrue(running.await())
        val seconds = (System.nanoTime() - removed) / 1e9
        assertTrue("Reading went on for $seconds s", seconds < 5)
        assertEquals(emptyList<Any>(), database.search.find("unique1"))
        assertEquals(0L, File("${File(context.cacheDir, "test.db").path}-files").listFiles()!!.size.toLong())
        database.close()
    }

    @Test
    fun anErrorInOneDocumentDoesNotStopTheOthers() = runBlocking {
        val indexing = indexing()
        val database = indexing.database
        database.put("lost", LongPdf.build(2))
        assertTrue(database.jobs.file("lost").delete())
        database.put("good", LongPdf.build(2))
        assertTrue(indexing.indexer.run())
        assertEquals(listOf("lost"), database.jobs.list().map { it.title })
        assertEquals("good", database.search.find("unique2").single().title)
        database.close()
    }

    /** How long the part takes that starts anew after a stop. */
    @Test
    fun splittingALongBookIsFast() = runBlocking {
        val indexing = indexing()
        indexing.database.put("book", LongPdf.words(3, 200_000).toByteArray(), DocumentKind.TEXT)
        val start = System.nanoTime()
        assertTrue(indexing.indexer.run())
        val counts = indexing.database.counts()
        Log.i("CortexIndexingTest", "200,000 words in ${(System.nanoTime() - start) / 1_000_000} ms, $counts")
        indexing.database.close()
    }

    private fun victimPid() = context.getSystemService(ActivityManager::class.java).runningAppProcesses
        .firstOrNull { it.processName.endsWith(":victim") }?.pid

    private fun fill(database: CortexDatabase) {
        // Reading takes most of the time for a PDF, and splitting for a text, so the kills hit both.
        repeat(DOCUMENTS / 2) {
            database.put("PDF $it", LongPdf.build(30, seed = it))
            database.put("Text $it", LongPdf.words(100 + it, 25_000).toByteArray(), DocumentKind.TEXT)
        }
    }

    /** Everything that a search or a citation uses. */
    private fun contents(database: CortexDatabase): List<String> = buildList {
        for (word in listOf("unique1", "unique17", "unique30", "word1", "word9 word17")) {
            database.search.find(word, limit = 30).forEach { add("$word ${it.title} ${it.page} ${it.start} ${it.text}") }
        }
        for (id in 1L..DOCUMENTS.toLong()) add(database.library.text(id))
        add(database.counts().toString())
    }

    @Test
    fun twentyKillsLoseAndDoubleNothing() = runBlocking {
        val calm = indexing("calm.db")
        fill(calm.database)
        val start = System.nanoTime()
        assertTrue(calm.indexer.run())
        val normal = (System.nanoTime() - start) / 1_000_000
        val expected = contents(calm.database)
        calm.database.close()

        val file = emptyFile(VICTIM)
        CortexDatabase.open(file).use(::fill)
        val random = Random(6)
        // A slow phone needs more time between kills, or all of them come while the first pages are read.
        val longest = 1_500 + (normal / 20).toInt()
        var kills = 0
        var attempts = 0
        var killedWhileWorking = 0
        var killedAfterReading = 0
        while (kills < 20) {
            val connected = CountDownLatch(1)
            val connection = object : ServiceConnection {
                override fun onServiceConnected(name: ComponentName, service: IBinder) = connected.countDown()
                override fun onServiceDisconnected(name: ComponentName) = Unit
            }
            context.bindService(Intent(context, VictimService::class.java), connection, Context.BIND_AUTO_CREATE)
            assertTrue("The process starts", connected.await(20, TimeUnit.SECONDS))
            val pid = victimPid()!!
            // Five stops in a row without a single saved page count as a broken document. On a slow phone, kills this
            // close together could reach that, so it gets more time before.
            delay(random.nextInt(longest) + if (attempts >= 3) 8_000L else 0L)
            Process.killProcess(pid)
            context.unbindService(connection)
            while (victimPid() == pid) delay(20)
            kills++
            // Looks at a copy, because opening the real one would tidy up.
            val copy = emptyFile("copy.db")
            for (end in listOf("", "-wal")) File(file.path + end).takeIf(File::exists)?.copyTo(File(copy.path + end))
            CortexDatabase.open(copy).use { database ->
                val left = database.jobs.list()
                if (left.isNotEmpty()) killedWhileWorking++
                attempts = left.firstOrNull()?.attempts ?: 0
                val pages = left.firstOrNull()?.let { database.jobs.pageCount(it.id) }
                if (pages == if (left.firstOrNull()?.kind == DocumentKind.TEXT) 1 else 30) killedAfterReading++
                Log.i("CortexIndexingTest", "Kill $kills: ${left.size} left, $pages pages, attempts ${left.firstOrNull()?.attempts}")
            }
        }
        val last = Indexing(context, file, PhoneState { null })
        assertTrue(last.indexer.run())
        assertEquals(emptyList<Any>(), last.database.jobs.list())
        assertEquals(expected, contents(last.database))
        last.database.close()
        Log.i("CortexIndexingTest", "Normal run $normal ms, $killedWhileWorking of 20 kills hit unfinished work, $killedAfterReading after reading")
        assertTrue("Only $killedWhileWorking kills came during the work", killedWhileWorking >= 15)
        assertTrue("Only $killedAfterReading kills came after reading", killedAfterReading >= 3)
    }
}
