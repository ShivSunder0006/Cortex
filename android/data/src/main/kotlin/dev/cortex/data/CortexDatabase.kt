package dev.cortex.data

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.driver.bundled.BundledSQLiteDriver
import androidx.sqlite.execSQL
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import java.io.File

/**
 * The one SQLite file of the app. One connection writes and one reads, so a search does not wait for an import.
 * Calls block: use them away from the main thread. Close it only when nothing uses it anymore.
 */
class CortexDatabase private constructor(
    file: File,
    private val writer: SQLiteConnection,
    private val reader: SQLiteConnection,
) : AutoCloseable {
    /** The imported files. The name of each is the hash of its content, which its document or import job knows. */
    private val path = file.path
    private val originals = File("$path-files")
    val library = Library(this, originals)
    val jobs = Jobs(this, originals)
    val search = Search(this)
    val packs = PackTable(this)

    private val mutableChanges = MutableStateFlow(0L)

    /** A new number after each change, so that a screen knows when to read again. */
    val changes: StateFlow<Long> = mutableChanges

    /** All of [block] is stored, or nothing. */
    internal fun <T> write(block: (SQLiteConnection) -> T): T = writeQuietly(block).also { mutableChanges.update { it + 1 } }

    /** For steps that no screen has to show. */
    internal fun <T> writeQuietly(block: (SQLiteConnection) -> T): T = synchronized(writer) { writer.transaction { block(writer) } }

    internal fun <T> read(block: (SQLiteConnection) -> T): T = synchronized(reader) { block(reader) }

    /**
     * Empties the write-ahead log. Until then it still holds the old content of every page that changed, also of
     * deleted text. Waits for a running search, because a reader would keep the log alive.
     */
    internal fun emptyLog() = synchronized(writer) {
        synchronized(reader) {
            check(writer.long("PRAGMA wal_checkpoint(TRUNCATE)") == 0L) { "The log is still in use" }
        }
    }

    /** Finishes deletions that were cut off, for example when Android stopped the app, and removes half copied files. */
    private fun finishDeletions() {
        emptyLog()
        val kept = read { db ->
            db.query("SELECT content_hash FROM document UNION ALL SELECT content_hash FROM index_job") { it.getText(0) }
        }.toSet()
        originals.listFiles().orEmpty().filter { it.name !in kept }.forEach(File::delete)
    }

    /** Rows per table, to compare two databases in tests and to show how large the library is. */
    fun counts(): Map<String, Long> = read { db ->
        listOf("document", "page", "chunk", "chunk_fts_docsize", "index_job", "job_page")
            .associateWith { db.long("SELECT count(*) FROM $it") }
    }

    internal fun fileBytes(): Long = listOf("", "-wal", "-shm").sumOf { File(path + it).length() }

    fun versions(): String = read { db ->
        db.query("SELECT sqlite_version(), vec_version()") { "SQLite ${it.getText(0)}, sqlite-vec ${it.getText(1)}" }.single()
    }

    override fun close() {
        synchronized(reader) { reader.close() }
        synchronized(writer) { writer.close() }
    }

    companion object {
        private val driver by lazy {
            BundledSQLiteDriver().apply { addExtension("libsqlite_vec.so", "sqlite3_vec_init") }
        }

        internal fun connect(file: File): SQLiteConnection = driver.open(file.path).apply {
            execSQL("PRAGMA busy_timeout = 5000")
            execSQL("PRAGMA foreign_keys = ON")
            execSQL("PRAGMA secure_delete = ON") // Freed space is overwritten with zeros.
            execSQL("PRAGMA temp_store = MEMORY") // No text in temporary files.
        }

        fun open(file: File): CortexDatabase {
            val writer = connect(file)
            try {
                writer.execSQL("PRAGMA journal_mode = WAL")
                Migrations.run(writer)
                val reader = connect(file).apply { execSQL("PRAGMA query_only = ON") }
                return CortexDatabase(file, writer, reader).apply { finishDeletions() }
            } catch (e: Throwable) {
                writer.close()
                throw e
            }
        }
    }
}
