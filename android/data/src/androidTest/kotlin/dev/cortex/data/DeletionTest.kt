package dev.cortex.data

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.cortex.retrieval.Chunk
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.Random

/** Searches the raw bytes of all files for what was deleted. */
@RunWith(AndroidJUnit4::class)
class DeletionTest {
    private val folder = File(InstrumentationRegistry.getInstrumentation().targetContext.cacheDir, "deletion")
    private val live = File(folder, "live")
    private val file = File(live, "cortex.db")
    private val random = Random(11)

    /** What to look for after a document is gone: rare words in every field, its hash, file and vectors. */
    private class Planted(val id: Long, val chunkIds: List<Long>, val traces: Map<String, ByteArray>)

    @Before
    fun clear() {
        folder.deleteRecursively()
        live.mkdirs()
    }

    private fun rareWord() = String(CharArray(14) { 'a' + random.nextInt(26) }) + (10 + random.nextInt(90))

    private fun vector() = FloatArray(32) { random.nextFloat() * 2 - 1 }

    private fun plant(database: CortexDatabase, space: VectorSpace, chunkCount: Int): Planted {
        val words = List(chunkCount * 60) { if (it % 20 == 0) rareWord() else "common${random.nextInt(300)}" }
        val text = words.joinToString(" ")
        val title = rareWord()
        val heading = rareWord()
        val hash = rareWord()
        val chunks = words.chunked(60).runningFold(Chunk(0, -1, "", "")) { last, part ->
            val start = last.end + 1
            val body = part.joinToString(" ")
            Chunk(start, start + body.length, body, heading)
        }.drop(1)
        val half = text.length / 2
        val pages = listOf(Page(text.take(half)), Page(text.drop(half)))
        val id = database.library.add(NewDocument(title, DocumentKind.PDF, id++, hash, pages), chunks)
        val chunkIds = database.read { db -> db.query("SELECT id FROM chunk WHERE document_id = ?", id) { it.getLong(0) } }
        val vectors = chunkIds.associateWith { vector() }
        database.library.addVectors(space, vectors)
        val content = rareWord()
        database.library.originalFile(id).apply { parentFile!!.mkdirs() }.writeText(content)

        val rare = listOf(title, heading, hash, content) + words.filterIndexed { i, _ -> i % 20 == 0 }
        // The keyword index leaves out beginnings that words share, so the end of each word is searched too.
        val traces = rare.associateWith(String::toByteArray) + rare.associate { it.takeLast(10) to it.takeLast(10).toByteArray() } +
            vectors.entries.associate { "vector ${it.key}" to space.quantize(it.value) }
        return Planted(id, chunkIds, traces)
    }

    private var id = 1L

    private fun contents(where: File) =
        where.walk().filter(File::isFile).associate { it.name to String(it.readBytes(), Charsets.ISO_8859_1) }

    private fun traces(where: File, planted: Planted) = traces(contents(where), planted)

    private fun traces(files: Map<String, String>, planted: Planted): List<String> =
        planted.traces.flatMap { (name, bytes) ->
            val wanted = String(bytes, Charsets.ISO_8859_1)
            files.filterValues { wanted in it }.keys.map { "$name in $it" }
        }

    private fun CortexDatabase.space() = library.vectorSpace("test", 32)

    @Test
    fun nothingIsLeftOfDeletedDocuments() = CortexDatabase.open(file).use { database ->
        val space = database.space()
        val planted = List(40) { plant(database, space, chunkCount = 1 + random.nextInt(12)) }
        val before = contents(live)
        for (one in planted) assertTrue("The search must see what is there", traces(before, one).size >= one.traces.size)
        val (gone, kept) = planted.shuffled(random).chunked(20)
        gone.forEach { database.library.delete(it.id) }
        // Later writes must not bring anything back from old copies of pages.
        val later = List(5) { plant(database, space, chunkCount = 3) }
        val after = contents(live)
        for (one in gone) assertEquals(emptyList<String>(), traces(after, one))
        for (one in kept + later) assertTrue(traces(after, one).size >= one.traces.size)
        val tables = listOf("chunk", "chunk_fts_docsize", space.table)
        val expected = (kept + later).sumOf { it.chunkIds.size }.toLong()
        assertEquals(tables.map { expected }, database.read { db -> tables.map { db.long("SELECT count(*) FROM $it") } })
        database.write { it.run("INSERT INTO chunk_fts(chunk_fts, rank) VALUES ('integrity-check', 1)") }
    }

    /** Shows that the test above can fail: without the settings, deleted words stay in the file. */
    @Test
    fun withoutTheSettingsTracesAreLeft() = CortexDatabase.open(file).use { database ->
        val space = database.space()
        val planted = List(10) { plant(database, space, chunkCount = 6) }
        fun leftAfterDeleting(one: Planted) = one.also { database.library.delete(it.id) }.let { traces(live, it) }
        assertEquals(emptyList<String>(), leftAfterDeleting(planted[0]))
        database.write { it.run("INSERT INTO chunk_fts(chunk_fts, rank) VALUES ('secure-delete', 0)") }
        assertTrue("Keyword index", leftAfterDeleting(planted[1]).isNotEmpty())
        database.write {
            it.run("INSERT INTO chunk_fts(chunk_fts, rank) VALUES ('secure-delete', 1)")
            it.run("PRAGMA secure_delete = OFF")
        }
        assertTrue("Free space", leftAfterDeleting(planted[2]).isNotEmpty())
    }

    /** A stopped app leaves its files as they are at that moment. So they are copied after each step and opened again. */
    @Test
    fun aKillAtAnyStepLeavesAllOrNothing() {
        lateinit var planted: Planted
        val steps = mutableListOf<String>()
        CortexDatabase.open(file).use { database ->
            val space = database.space()
            planted = List(6) { plant(database, space, chunkCount = 8) }[2]
            database.library.afterStep = { step ->
                live.copyRecursively(File(folder, step))
                steps += step
            }
            database.library.delete(planted.id)
        }
        assertEquals(listOf("inside", "rows", "log"), steps)
        assertTrue("Before the restart, traces are still there", traces(File(folder, "rows"), planted).isNotEmpty())
        for (step in steps) {
            val copy = File(folder, step)
            CortexDatabase.open(File(copy, "cortex.db")).use { database ->
                val left = traces(copy, planted)
                if (step == "inside") {
                    assertTrue("The document is complete", left.size >= planted.traces.size)
                    database.library.delete(planted.id)
                    assertEquals(emptyList<String>(), traces(copy, planted))
                } else {
                    assertEquals(step, emptyList<String>(), left)
                }
                assertEquals(5L, database.read { it.long("SELECT count(*) FROM document") })
                assertEquals(5, File(copy, "cortex.db-files").list()!!.size)
            }
        }
    }
}
