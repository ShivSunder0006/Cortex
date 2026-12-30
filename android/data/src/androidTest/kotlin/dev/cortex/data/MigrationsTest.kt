package dev.cortex.data

import androidx.sqlite.execSQL
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class MigrationsTest {
    private val one = listOf("CREATE TABLE a(x)", "INSERT INTO a VALUES (1)")
    private val two = listOf("ALTER TABLE a ADD COLUMN y", "UPDATE a SET y = 2")

    @Test
    fun onlyMissingStepsRun() = CortexDatabase.connect(emptyFile()).use { db ->
        Migrations.run(db, listOf(one))
        Migrations.run(db, listOf(one, two))
        Migrations.run(db, listOf(one, two))
        assertEquals(listOf(1L to 2L), db.query("SELECT x, y FROM a") { it.getLong(0) to it.getLong(1) })
        assertEquals(2L, db.long("PRAGMA user_version"))
    }

    @Test
    fun aFailedStepLeavesTheOldVersion() = CortexDatabase.connect(emptyFile()).use { db ->
        Migrations.run(db, listOf(one))
        assertThrows(Exception::class.java) { Migrations.run(db, listOf(one, two + "NOT SQL")) }
        assertEquals(1L, db.long("PRAGMA user_version"))
        assertEquals(1L, db.long("SELECT count(*) FROM pragma_table_info('a')"))
        Migrations.run(db, listOf(one, two))
        assertEquals(2L, db.long("SELECT y FROM a"))
    }

    @Test
    fun aNewerDatabaseIsNotTouched() {
        val file = emptyFile()
        CortexDatabase.connect(file).use { it.execSQL("PRAGMA user_version = 99") }
        assertThrows(IllegalStateException::class.java) { CortexDatabase.open(file) }
    }

    /** From step 2 on, each step gets a test with data from the version before. */
    @Test
    fun step2KeepsDocuments() {
        val file = emptyFile()
        CortexDatabase.connect(file).use { db ->
            Migrations.run(db, Migrations.ALL.take(1))
            db.execSQL("INSERT INTO document VALUES (7, 'Log', 'pdf', 5, 'hash', 1)")
            db.execSQL("INSERT INTO page VALUES (7, 1, 0, 'glaze', 'text')")
            db.execSQL("INSERT INTO chunk VALUES (9, 7, 1, 0, 5, '', 'glaze')")
            db.execSQL("INSERT INTO chunk_fts(rowid, search_text) VALUES (9, 'glaze')")
        }
        CortexDatabase.open(file).use { database ->
            assertEquals(7L, database.search.find("glaze").single().documentId)
            assertEquals("TEXT", database.read { db -> db.query("SELECT state FROM page") { it.getText(0) }.single() })
            assertEquals(emptyList<IndexJob>(), database.jobs.list())
        }
    }

    @Test
    fun step3KeepsWaitingImports() {
        val file = emptyFile()
        CortexDatabase.connect(file).use { db ->
            Migrations.run(db, Migrations.ALL.take(2))
            db.execSQL("INSERT INTO document VALUES (7, 'Log', 'pdf', 5, 'hash', 1)")
        }
        CortexDatabase.open(file).use { database ->
            assertEquals("Log", database.library.document(7)!!.title)
            assertEquals(emptyList<PackRow>(), database.packs.list())
        }
    }

    @Test
    fun step4KeepsWaitingImports() {
        val file = emptyFile()
        CortexDatabase.connect(file).use { db ->
            Migrations.run(db, Migrations.ALL.take(3))
            db.execSQL("INSERT INTO index_job(title, kind, captured_at, content_hash) VALUES ('Log', 'pdf', 5, 'hash')")
        }
        CortexDatabase.open(file).use { database ->
            assertEquals(listOf("Log" to false), database.jobs.list().map { it.title to it.onlyTurned })
            assertEquals(emptyMap<Int, PageTurn>(), database.jobs.turns("hash"))
        }
    }

    @Test
    fun contentsSurviveClosing() {
        val file = emptyFile()
        CortexDatabase.open(file).use { it.library.add(document("glaze"), whole("glaze")) }
        CortexDatabase.open(file).use { assertEquals("glaze", it.search.find("glaze").single().text) }
    }
}
