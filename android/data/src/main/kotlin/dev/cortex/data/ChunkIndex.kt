package dev.cortex.data

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.driver.bundled.BundledSQLiteDriver
import androidx.sqlite.execSQL
import kotlin.math.roundToInt

data class ChunkHit(val chunkId: Long, val text: String, val score: Double)

/**
 * Phase 0 spike: keyword search and vector search in one SQL query, inside one SQLite file.
 *
 * It exists to prove that FTS5 and sqlite-vec work together on real phones. The full schema with
 * documents, offsets and migrations arrives in Phase 3.
 */
class ChunkIndex private constructor(private val db: SQLiteConnection, private val dimensions: Int) : AutoCloseable {

    fun versions(): String = db.prepare("SELECT sqlite_version(), vec_version()").use {
        it.step()
        "SQLite ${it.getText(0)}, sqlite-vec ${it.getText(1)}"
    }

    fun add(chunkId: Long, text: String, embedding: FloatArray, capturedAt: Long) {
        db.execSQL("BEGIN")
        try {
            db.prepare("INSERT INTO chunk(id, text, captured_at) VALUES (?, ?, ?)").use {
                it.bindLong(1, chunkId)
                it.bindText(2, text)
                it.bindLong(3, capturedAt)
                it.step()
            }
            db.prepare("INSERT INTO chunk_fts(rowid, text) VALUES (?, ?)").use {
                it.bindLong(1, chunkId)
                it.bindText(2, text)
                it.step()
            }
            db.prepare("INSERT INTO chunk_vec(chunk_id, embedding, captured_at) VALUES (?, vec_int8(?), ?)").use {
                it.bindLong(1, chunkId)
                it.bindBlob(2, quantize(embedding))
                it.bindLong(3, capturedAt)
                it.step()
            }
            db.execSQL("COMMIT")
        } catch (e: Throwable) {
            db.execSQL("ROLLBACK")
            throw e
        }
    }

    fun delete(chunkId: Long) {
        db.execSQL("BEGIN")
        try {
            // An external-content FTS table needs the old text to remove its index entries.
            db.prepare(
                "INSERT INTO chunk_fts(chunk_fts, rowid, text) SELECT 'delete', id, text FROM chunk WHERE id = ?",
            ).use { it.bindLong(1, chunkId); it.step() }
            for (sql in listOf("DELETE FROM chunk_vec WHERE chunk_id = ?", "DELETE FROM chunk WHERE id = ?")) {
                db.prepare(sql).use { it.bindLong(1, chunkId); it.step() }
            }
            db.execSQL("COMMIT")
        } catch (e: Throwable) {
            db.execSQL("ROLLBACK")
            throw e
        }
    }

    /** Hybrid search: BM25 and vector results merged with reciprocal rank fusion. */
    fun search(query: String, embedding: FloatArray, capturedAfter: Long = 0, limit: Int = 10): List<ChunkHit> =
        db.prepare(HYBRID_SQL).use {
            // An empty string is not a valid FTS5 query, so fall back to a word that cannot exist.
            it.bindText(1, FtsQuery.from(query) ?: "\"\u0001\"")
            it.bindBlob(2, quantize(embedding))
            it.bindLong(3, capturedAfter)
            it.bindLong(4, limit.toLong())
            buildList { while (it.step()) add(ChunkHit(it.getLong(0), it.getText(1), it.getDouble(2))) }
        }

    fun counts(): Triple<Long, Long, Long> = Triple(count("chunk"), count("chunk_vec"), ftsMatches())

    private fun count(table: String): Long =
        db.prepare("SELECT count(*) FROM $table").use { it.step(); it.getLong(0) }

    // count(*) on an external-content table reads the content table, so ask the index itself.
    private fun ftsMatches(): Long =
        db.prepare("SELECT count(*) FROM chunk_fts_docsize").use { it.step(); it.getLong(0) }

    private fun quantize(vector: FloatArray): ByteArray {
        require(vector.size == dimensions) { "Expected $dimensions dimensions, got ${vector.size}" }
        return ByteArray(vector.size) { (vector[it] * 127).roundToInt().coerceIn(-127, 127).toByte() }
    }

    override fun close() = db.close()

    companion object {
        private const val CANDIDATES = 30

        private val HYBRID_SQL = """
            WITH keyword AS (
                SELECT rowid AS id, row_number() OVER (ORDER BY rank) AS position
                FROM (
                    SELECT chunk_fts.rowid, chunk_fts.rank
                    FROM chunk_fts JOIN chunk ON chunk.id = chunk_fts.rowid
                    WHERE chunk_fts MATCH ?1 AND chunk.captured_at >= ?3
                    ORDER BY chunk_fts.rank LIMIT $CANDIDATES
                )
            ),
            semantic AS (
                SELECT chunk_id AS id, row_number() OVER (ORDER BY distance) AS position
                FROM chunk_vec
                WHERE embedding MATCH vec_int8(?2) AND k = $CANDIDATES AND captured_at >= ?3
            ),
            fused AS (
                SELECT id, sum(1.0 / (60 + position)) AS score
                FROM (SELECT * FROM keyword UNION ALL SELECT * FROM semantic)
                GROUP BY id
            )
            SELECT chunk.id, chunk.text, fused.score
            FROM fused JOIN chunk ON chunk.id = fused.id
            ORDER BY fused.score DESC, chunk.id
            LIMIT ?4
        """.trimIndent()

        private val driver by lazy {
            BundledSQLiteDriver().apply { addExtension("libsqlite_vec.so", "sqlite3_vec_init") }
        }

        /** @param path a file path, or `:memory:` */
        fun open(path: String, dimensions: Int): ChunkIndex {
            val db = driver.open(path)
            db.execSQL(
                "CREATE TABLE IF NOT EXISTS chunk(" +
                    "id INTEGER PRIMARY KEY, text TEXT NOT NULL, captured_at INTEGER NOT NULL)",
            )
            db.execSQL(
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(" +
                    "text, content='chunk', content_rowid='id', tokenize='porter unicode61')",
            )
            db.execSQL(
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vec USING vec0(" +
                    "chunk_id INTEGER PRIMARY KEY, embedding int8[$dimensions] distance_metric=cosine, " +
                    "captured_at INTEGER)",
            )
            return ChunkIndex(db, dimensions)
        }
    }
}
