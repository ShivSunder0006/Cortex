package dev.cortex.data

import androidx.sqlite.SQLiteConnection
import dev.cortex.retrieval.Chunk
import java.io.File

/**
 * @param failure why it was given up, a name of `ParseFailure` in the parser. Null while it waits.
 * @param onlyTurned if only the pages that a person has turned are read again
 */
data class IndexJob(
    val id: Long,
    val title: String,
    val kind: DocumentKind,
    val capturedAt: Long,
    val contentHash: String,
    val attempts: Int,
    val failure: String?,
    val onlyTurned: Boolean = false,
)

/** @param quarters clockwise that bring the top of the page up, or -1 to find that out. @param waiting if it was not read that way yet */
data class PageTurn(val quarters: Int, val waiting: Boolean)

sealed interface Enqueued {
    data class New(val jobId: Long) : Enqueued

    /** The same content is still waiting. If it had failed, it is tried again. */
    data class Waiting(val jobId: Long) : Enqueued
    data class InLibrary(val documentId: Long) : Enqueued
}

/** Imports that are not finished. Everything is in the database, so nothing is lost when the app is stopped. */
class Jobs internal constructor(private val database: CortexDatabase, private val originals: File) {
    /** The imported file of a job or document with this content. */
    fun file(contentHash: String) = File(originals, contentHash)

    /** For a file that is still being copied. If that is never finished, the next start of the app removes it. */
    fun newFile(): File {
        originals.mkdirs()
        return File.createTempFile("new", null, originals)
    }

    /** @param content from [newFile], complete. It is moved to its place, or deleted if the content is already known. */
    fun enqueue(title: String, kind: DocumentKind, capturedAt: Long, contentHash: String, content: File): Enqueued = try {
        database.write { db ->
            val document = db.query("SELECT id FROM document WHERE content_hash = ?", contentHash) { it.getLong(0) }
            if (document.isNotEmpty()) return@write Enqueued.InLibrary(document.single())
            val waiting = db.query("SELECT id FROM index_job WHERE content_hash = ?", contentHash) { it.getLong(0) }
            if (waiting.isNotEmpty()) {
                db.run("UPDATE index_job SET attempts = 0, failure = NULL WHERE id = ? AND failure IS NOT NULL", waiting.single())
                return@write Enqueued.Waiting(waiting.single())
            }
            // Moved before the job is saved: a job without a file would be worse than a file without a job.
            check(content.renameTo(file(contentHash))) { "Could not keep the imported file" }
            val id = db.long(
                "INSERT INTO index_job(title, kind, captured_at, content_hash) VALUES (?, ?, ?, ?) RETURNING id",
                title, kind.id, capturedAt, contentHash,
            )
            Enqueued.New(id)
        }
    } finally {
        content.delete()
    }

    fun list(): List<IndexJob> = select("ORDER BY id")

    /** The next one to work on, or null. */
    fun next(): IndexJob? = select("WHERE failure IS NULL ORDER BY id LIMIT 1").firstOrNull()

    private fun select(rest: String): List<IndexJob> = database.read { db ->
        db.query("SELECT id, title, kind, captured_at, content_hash, attempts, failure, only_turned FROM index_job $rest") {
            IndexJob(
                it.getLong(0), it.getText(1), DocumentKind.of(it.getText(2)), it.getLong(3), it.getText(4),
                it.getLong(5).toInt(), if (it.isNull(6)) null else it.getText(6), it.getLong(7) == 1L,
            )
        }
    }

    fun started(jobId: Long) = database.write { it.run("UPDATE index_job SET attempts = attempts + 1 WHERE id = ?", jobId) }

    /** Stopping for a good reason does not count as a failed attempt. */
    fun paused(jobId: Long) = database.write { it.run("UPDATE index_job SET attempts = 0 WHERE id = ?", jobId) }

    fun pageCount(jobId: Long): Int = database.read { it.long("SELECT count(*) FROM job_page WHERE job_id = ?", jobId).toInt() }

    /** Raw pages, as the parser gave them, with their state. */
    fun pages(jobId: Long): List<Pair<String, String>> = database.read { db ->
        db.query("SELECT text, state FROM job_page WHERE job_id = ? ORDER BY number", jobId) { it.getText(0) to it.getText(1) }
    }

    /** @param before how many pages were already saved. @return false if somebody removed the job in the meantime */
    fun addPages(jobId: Long, before: Int, pages: List<Pair<String, String>>): Boolean = database.write { db ->
        if (db.long("SELECT count(*) FROM index_job WHERE id = ?", jobId) == 0L) return@write false
        pages.forEachIndexed { i, (text, state) ->
            db.run("INSERT INTO job_page(job_id, number, text, state) VALUES (?, ?, ?, ?)", jobId, before + i + 1, text, state)
        }
        db.run("UPDATE index_job SET attempts = 0 WHERE id = ?", jobId)
        true
    }

    /**
     * Puts every PDF with pictures or unknown letters into the queue again. It stays in the library as it is, until [finish]
     * replaces it.
     */
    fun readPicturesAgain() = database.write { db ->
        // These read all pages, also the turned ones, so they take the place of jobs for single pages.
        val single = """
            SELECT id FROM index_job WHERE only_turned = 1 AND content_hash IN
            (SELECT content_hash FROM document WHERE id IN (SELECT document_id FROM page WHERE state IN ('SCAN', 'UNREADABLE')))
        """
        db.run("DELETE FROM job_page WHERE job_id IN ($single)")
        db.run("DELETE FROM index_job WHERE id IN ($single)")
        db.run(
            """
            INSERT OR IGNORE INTO index_job(title, kind, captured_at, content_hash)
            SELECT title, kind, captured_at, content_hash FROM document
            WHERE kind = 'pdf' AND id IN (SELECT document_id FROM page WHERE state IN ('SCAN', 'UNREADABLE')) ORDER BY id
            """,
        )
    }

    /** Reads one page of a PDF in the library again. As with [readPicturesAgain], the document stays as it is until then. @param number starts at 1 */
    fun turn(documentId: Long, number: Int, quarters: Int) = database.write { db ->
        val hash = db.query("SELECT content_hash FROM document WHERE id = ?", documentId) { it.getText(0) }.singleOrNull() ?: return@write
        db.run("INSERT OR REPLACE INTO page_turn(content_hash, number, quarters, waiting) VALUES (?, ?, ?, 1)", hash, number, quarters)
        // A job that is already running may be past this page, so a new one takes its place.
        val wasWhole = db.long("SELECT count(*) FROM index_job WHERE content_hash = ? AND only_turned = 0", hash) > 0
        db.run("DELETE FROM job_page WHERE job_id IN (SELECT id FROM index_job WHERE content_hash = ?)", hash)
        db.run("DELETE FROM index_job WHERE content_hash = ?", hash)
        val job = db.long(
            """
            INSERT INTO index_job(title, kind, captured_at, content_hash, only_turned)
            SELECT title, kind, captured_at, content_hash, ? FROM document WHERE id = ? RETURNING id
            """,
            if (wasWhole) 0 else 1, documentId,
        )
        if (!wasWhole) db.run("INSERT INTO job_page(job_id, number, text, state) SELECT ?, number, text, state FROM page WHERE document_id = ?", job, documentId)
    }

    /** By page number, which starts at 1. */
    fun turns(contentHash: String): Map<Int, PageTurn> = database.read { db ->
        db.query("SELECT number, quarters, waiting FROM page_turn WHERE content_hash = ? ORDER BY number", contentHash) {
            it.getLong(0).toInt() to PageTurn(it.getLong(1).toInt(), it.getLong(2) == 1L)
        }.toMap()
    }

    /** @param page text and state, or null if it could not be read that way. @return false if somebody removed the job in the meantime */
    fun turned(jobId: Long, number: Int, page: Pair<String, String>?): Boolean = database.write { db ->
        if (db.long("SELECT count(*) FROM index_job WHERE id = ?", jobId) == 0L) return@write false
        if (page != null) db.run("UPDATE job_page SET text = ?, state = ? WHERE job_id = ? AND number = ?", page.first, page.second, jobId, number)
        else db.run("DELETE FROM page_turn WHERE number = ? AND content_hash = (SELECT content_hash FROM index_job WHERE id = ?)", number, jobId)
        true
    }

    private fun forgetWaitingTurns(db: SQLiteConnection, jobId: Long) =
        db.run("DELETE FROM page_turn WHERE waiting = 1 AND content_hash = (SELECT content_hash FROM index_job WHERE id = ?)", jobId)

    private fun isInLibrary(db: SQLiteConnection, jobId: Long) = db.long(
        "SELECT count(*) FROM document WHERE content_hash = (SELECT content_hash FROM index_job WHERE id = ?)", jobId,
    ) > 0

    /** Turns the job into a document, in one step. If it was read again, it replaces the old version and keeps its number. Null if somebody removed the job in the meantime. */
    fun finish(jobId: Long, document: NewDocument, chunks: List<Chunk>): Long? = database.write { db ->
        if (db.long("SELECT count(*) FROM index_job WHERE id = ?", jobId) == 0L) return@write null
        db.run("DELETE FROM job_page WHERE job_id = ?", jobId)
        db.run("DELETE FROM index_job WHERE id = ?", jobId)
        db.run("UPDATE page_turn SET waiting = 0 WHERE content_hash = ?", document.contentHash)
        val old = db.query("SELECT id FROM document WHERE content_hash = ?", document.contentHash) { it.getLong(0) }.singleOrNull()
        old?.let { database.library.deleteRows(db, it) }
        database.library.insert(db, document, chunks, old)
    }

    /** A document that could not be read again stays as it is, so there is nothing to tell. */
    fun failed(jobId: Long, reason: String) = database.write { db ->
        forgetWaitingTurns(db, jobId)
        db.run("DELETE FROM job_page WHERE job_id = ?", jobId)
        if (isInLibrary(db, jobId)) db.run("DELETE FROM index_job WHERE id = ?", jobId)
        else db.run("UPDATE index_job SET failure = ? WHERE id = ?", reason, jobId)
    }

    fun retry(jobId: Long) = database.write { it.run("UPDATE index_job SET attempts = 0, failure = NULL WHERE id = ?", jobId) }

    /** Cancels an import and removes all of it, like [Library.delete]. A document that was to be read again stays. */
    fun remove(jobId: Long) {
        val hash = database.write { db ->
            val hash = if (isInLibrary(db, jobId)) null
            else db.query("SELECT content_hash FROM index_job WHERE id = ?", jobId) { it.getText(0) }.singleOrNull()
            forgetWaitingTurns(db, jobId)
            db.run("DELETE FROM job_page WHERE job_id = ?", jobId)
            db.run("DELETE FROM index_job WHERE id = ?", jobId)
            hash
        } ?: return
        database.emptyLog()
        val file = file(hash)
        check(file.delete() || !file.exists()) { "Could not delete the file of import $jobId" }
    }
}
