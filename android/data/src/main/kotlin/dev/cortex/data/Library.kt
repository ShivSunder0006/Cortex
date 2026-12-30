package dev.cortex.data

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.execSQL
import dev.cortex.retrieval.Chunk
import dev.cortex.retrieval.Chunker
import java.io.File
import kotlin.math.roundToInt

/** @param id stored in the database, so never change it */
enum class DocumentKind(val id: String) {
    NOTE("note"), TEXT("text"), MARKDOWN("markdown"), PDF("pdf"), WEB("web");

    companion object {
        fun of(id: String) = entries.first { it.id == id }
    }
}

/**
 * @param readBy how the text was obtained, for example `text` or the name of an OCR reader
 * @param state how well it could be read, a name of `PageState` in the parser
 */
data class Page(val text: String, val readBy: String = "text", val state: String = "TEXT")

/**
 * @param capturedAt milliseconds since 1970
 * @param contentHash finds the same file or text when it is imported again
 * @param pages joined without anything in between, they are the text that was split into chunks
 */
data class NewDocument(
    val title: String,
    val kind: DocumentKind,
    val capturedAt: Long,
    val contentHash: String,
    val pages: List<Page>,
)

/** The vectors of one embedding model. Vectors of different models cannot be compared. */
data class VectorSpace(val id: Long, val name: String, val dimensions: Int) {
    internal val table get() = "chunk_vec_$id"

    /** Unit-length vectors as 8-bit numbers, like `quantize` in `dense.py`. */
    internal fun quantize(vector: FloatArray): ByteArray {
        require(vector.size == dimensions) { "Expected $dimensions dimensions, got ${vector.size}" }
        return ByteArray(vector.size) { (vector[it] * 127).roundToInt().coerceIn(-127, 127).toByte() }
    }
}

/**
 * One line in the list of documents.
 *
 * @param pagesWithoutText pages that could not be read, for example pictures
 */
data class DocumentInfo(
    val id: Long,
    val title: String,
    val kind: DocumentKind,
    val capturedAt: Long,
    val pages: Int,
    val pagesWithoutText: Int,
)

/** @param documentBytes the imported files, @param indexBytes the database with texts and search index */
data class StorageUse(val documentBytes: Long, val indexBytes: Long)

class Library internal constructor(private val database: CortexDatabase, private val originals: File) {
    /** Lets a test look at the files between two steps of a deletion. */
    internal var afterStep: (String) -> Unit = {}

    /** Where the imported file of a document is. */
    fun originalFile(documentId: Long): File = database.read { db ->
        File(originals, db.query("SELECT content_hash FROM document WHERE id = ?", documentId) { it.getText(0) }.single())
    }

    /** Saves a document. Keyword search finds it right away, vector search after [addVectors]. */
    fun add(document: NewDocument, chunks: List<Chunk>): Long = database.write { db -> insert(db, document, chunks) }

    /** @param oldId the number it had before, if it was read again */
    internal fun insert(db: SQLiteConnection, document: NewDocument, chunks: List<Chunk>, oldId: Long? = null): Long {
        val id = db.long(
            "INSERT INTO document(id, title, kind, captured_at, content_hash, chunker_version) VALUES (${oldId ?: "NULL"}, ?, ?, ?, ?, ?) RETURNING id",
            document.title, document.kind.id, document.capturedAt, document.contentHash, Chunker.VERSION,
        )
        val pageStarts = document.pages.runningFold(0) { at, page -> at + page.text.length }.dropLast(1)
        document.pages.forEachIndexed { i, page ->
            db.run(
                "INSERT INTO page(document_id, number, start_at, text, read_by, state) VALUES (?, ?, ?, ?, ?, ?)",
                id, i + 1, pageStarts[i], page.text, page.readBy, page.state,
            )
        }
        for (chunk in chunks) {
            val searchText = Chunker.searchText(document.title, chunk)
            val chunkId = db.long(
                "INSERT INTO chunk(document_id, page, start_at, end_at, heading, search_text) VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
                id, pageStarts.indexOfLast { it <= chunk.start } + 1, chunk.start, chunk.end, chunk.heading, searchText,
            )
            db.run("INSERT INTO chunk_fts(rowid, search_text) VALUES (?, ?)", chunkId, searchText)
        }
        return id
    }

    fun findByHash(contentHash: String): Long? = database.read { db ->
        db.query("SELECT id FROM document WHERE content_hash = ?", contentHash) { it.getLong(0) }.firstOrNull()
    }

    /** The last ones that were imported, whatever the date of the file. */
    fun recentlyAdded(limit: Int): List<DocumentInfo> = infos("ORDER BY id DESC LIMIT ?", limit)

    /** Newest first, by date of the file or note. @param kinds empty means all */
    fun documents(kinds: Set<DocumentKind> = emptySet()): List<DocumentInfo> {
        val only = if (kinds.isEmpty()) "" else kinds.joinToString(prefix = "WHERE kind IN (", postfix = ")") { "'${it.id}'" }
        return infos("$only ORDER BY captured_at DESC, id DESC")
    }

    /** Null if it was deleted. */
    fun document(documentId: Long): DocumentInfo? = infos("WHERE id = ?", documentId).firstOrNull()

    private fun infos(rest: String, vararg values: Any): List<DocumentInfo> = database.read { db ->
        db.query(
            """
            SELECT id, title, kind, captured_at, (SELECT count(*) FROM page WHERE document_id = document.id),
                (SELECT count(*) FROM page WHERE document_id = document.id AND state IN ('SCAN', 'UNREADABLE', 'DAMAGED'))
            FROM document $rest
            """,
            *values,
        ) {
            DocumentInfo(
                it.getLong(0), it.getText(1), DocumentKind.of(it.getText(2)), it.getLong(3),
                it.getLong(4).toInt(), it.getLong(5).toInt(),
            )
        }
    }

    /** @param number starts at 1. @return a name of `PageState` in the parser, or null if there is no such page */
    fun pageState(documentId: Long, number: Int): String? = database.read { db ->
        db.query("SELECT state FROM page WHERE document_id = ? AND number = ?", documentId, number) { it.getText(0) }.firstOrNull()
    }

    fun pages(documentId: Long): List<Page> = database.read { db ->
        db.query("SELECT text, read_by, state FROM page WHERE document_id = ? ORDER BY number", documentId) {
            Page(it.getText(0), it.getText(1), it.getText(2))
        }
    }

    /** The page that holds a [position] of the text. A passage can begin on one page and go on on the next. */
    fun pageAt(documentId: Long, position: Int): Int = database.read { db ->
        db.long("SELECT coalesce(max(number), 1) FROM page WHERE document_id = ? AND start_at <= ?", documentId, position).toInt()
    }

    fun storage(): StorageUse = StorageUse(
        documentBytes = originals.listFiles().orEmpty().sumOf { it.length() },
        indexBytes = database.fileBytes(),
    )

    /** The text that chunk positions refer to. */
    fun text(documentId: Long): String = pages(documentId).joinToString("") { it.text }

    /**
     * Removes a document so that nothing of it is left in the files of the app. If the app is stopped before the first
     * step ends, the document is still complete. After that it is gone, and the next start does the remaining steps.
     */
    fun delete(documentId: Long) {
        val original = originalFile(documentId)
        database.write { db ->
            // It may be waiting to be read again.
            val job = "SELECT id FROM index_job WHERE content_hash = (SELECT content_hash FROM document WHERE id = ?)"
            db.run("DELETE FROM job_page WHERE job_id IN ($job)", documentId)
            db.run("DELETE FROM index_job WHERE id IN ($job)", documentId)
            db.run("DELETE FROM page_turn WHERE content_hash = (SELECT content_hash FROM document WHERE id = ?)", documentId)
            deleteRows(db, documentId)
        }
        afterStep("rows")
        database.emptyLog()
        afterStep("log")
        check(original.delete() || !original.exists()) { "Could not delete the file of document $documentId" }
    }

    internal fun deleteRows(db: SQLiteConnection, documentId: Long) {
        // The keyword index does not hold the text itself. It needs it once more to remove the right entries.
        db.run(
            "INSERT INTO chunk_fts(chunk_fts, rowid, search_text) SELECT 'delete', id, search_text FROM chunk WHERE document_id = ?",
            documentId,
        )
        for (space in spaces(db)) {
            db.run("DELETE FROM ${space.table} WHERE chunk_id IN (SELECT id FROM chunk WHERE document_id = ?)", documentId)
        }
        db.run("DELETE FROM chunk WHERE document_id = ?", documentId)
        db.run("DELETE FROM page WHERE document_id = ?", documentId)
        db.run("DELETE FROM document WHERE id = ?", documentId)
        afterStep("inside")
    }

    /** Finds the space of an embedding model, or creates it. */
    fun vectorSpace(name: String, dimensions: Int): VectorSpace = database.write { db ->
        val known = spaces(db).firstOrNull { it.name == name }
        if (known != null) {
            check(known.dimensions == dimensions) { "$name has ${known.dimensions} dimensions, not $dimensions" }
            return@write known
        }
        val id = db.long("INSERT INTO vector_space(name, dimensions) VALUES (?, ?) RETURNING id", name, dimensions)
        VectorSpace(id, name, dimensions).also {
            db.execSQL(
                "CREATE VIRTUAL TABLE ${it.table} USING vec0(" +
                    "chunk_id INTEGER PRIMARY KEY, embedding int8[$dimensions] distance_metric=cosine)",
            )
        }
    }

    fun findVectorSpace(name: String): VectorSpace? = database.read { db -> spaces(db).firstOrNull { it.name == name } }

    /** Removes the vectors of all other models. */
    fun removeOtherSpaces(space: VectorSpace) = database.writeQuietly { db ->
        for (other in spaces(db).filter { it.id != space.id }) {
            db.execSQL("DROP TABLE ${other.table}")
            db.run("DELETE FROM vector_space WHERE id = ?", other.id)
        }
    }

    /** How many chunks have not had their turn yet. @param space null if there are no vectors at all */
    fun waitingForVectors(space: VectorSpace?): Int = database.read { db ->
        db.long("SELECT count(*) FROM chunk WHERE id > coalesce((SELECT done_until FROM vector_space WHERE id = ?), 0)", space?.id ?: 0).toInt()
    }

    /** The next chunks that need a vector: number, and the text that search reads. */
    fun withoutVectors(space: VectorSpace, limit: Int): List<Pair<Long, String>> = database.read { db ->
        db.query(
            "SELECT id, search_text FROM chunk WHERE id > (SELECT done_until FROM vector_space WHERE id = ?) ORDER BY id LIMIT ?", space.id, limit,
        ) { it.getLong(0) to it.getText(1) }
    }

    /** Saves what was made for the next chunks, in their order. Null means that it did not work for this chunk. */
    fun saveVectors(space: VectorSpace, vectors: Map<Long, FloatArray?>) = database.writeQuietly { db ->
        insertVectors(db, space, vectors.mapNotNull { (id, vector) -> vector?.let { id to it } }.toMap())
        db.run("UPDATE vector_space SET done_until = ? WHERE id = ?", vectors.keys.max(), space.id)
    }

    /** Adds or replaces vectors, by chunk. Chunks that were deleted in the meantime are skipped. */
    fun addVectors(space: VectorSpace, vectors: Map<Long, FloatArray>) = database.write { db -> insertVectors(db, space, vectors) }

    private fun insertVectors(db: SQLiteConnection, space: VectorSpace, vectors: Map<Long, FloatArray>) {
        for ((chunkId, vector) in vectors) {
            if (db.long("SELECT count(*) FROM chunk WHERE id = ?", chunkId) == 0L) continue
            db.run("DELETE FROM ${space.table} WHERE chunk_id = ?", chunkId)
            db.run("INSERT INTO ${space.table}(chunk_id, embedding) VALUES (?, vec_int8(?))", chunkId, space.quantize(vector))
        }
    }

    private fun spaces(db: SQLiteConnection): List<VectorSpace> =
        db.query("SELECT id, name, dimensions FROM vector_space") { VectorSpace(it.getLong(0), it.getText(1), it.getLong(2).toInt()) }
}
