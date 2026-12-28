package dev.cortex.indexing

import android.content.ContentResolver
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import dev.cortex.data.DocumentKind
import dev.cortex.data.Enqueued
import dev.cortex.data.Jobs
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest

sealed interface ImportResult {
    data class Accepted(val enqueued: Enqueued) : ImportResult

    /** Only PDF, text and Markdown can be read. */
    data object Unsupported : ImportResult
    data object TooLarge : ImportResult

    /** The other app did not hand over the file, or there is no space left. */
    data object Unreadable : ImportResult
    data object Empty : ImportResult
}

/** Copies what a person picks, shares or writes into the app. Reading it is the job of [Indexer]. */
class Importer internal constructor(private val jobs: Jobs, private val content: ContentResolver) {
    /** @param uri from the file picker or another app */
    suspend fun file(uri: Uri): ImportResult = withContext(Dispatchers.IO) {
        // A `file:` address from another app could point at our own private files.
        if (uri.scheme != ContentResolver.SCHEME_CONTENT) return@withContext ImportResult.Unreadable
        try {
            val about = describe(uri)
            val kind = kindOf(about.name, content.getType(uri)) ?: return@withContext ImportResult.Unsupported
            val stream = content.openInputStream(uri) ?: return@withContext ImportResult.Unreadable
            stream.use { save(it, titleOf(about.name.substringBeforeLast('.')), kind, about.changedAt) }
        } catch (e: IOException) {
            ImportResult.Unreadable
        } catch (e: SecurityException) {
            ImportResult.Unreadable
        } catch (e: RuntimeException) { // Whatever the other app throws arrives here.
            currentCoroutineContext().ensureActive()
            ImportResult.Unreadable
        }
    }

    suspend fun note(text: String): ImportResult = text(text, titleOf(text), DocumentKind.NOTE)

    /** Text that another app shares, for example a part of a web page. @param subject often the title of the page */
    suspend fun sharedText(text: String, subject: String?): ImportResult =
        text(text, titleOf(subject.orEmpty()).ifEmpty { titleOf(text) }, DocumentKind.WEB)

    private suspend fun text(text: String, title: String, kind: DocumentKind): ImportResult {
        if (text.isBlank()) return ImportResult.Empty
        return withContext(Dispatchers.IO) {
            try {
                save(text.toByteArray().inputStream(), title, kind, System.currentTimeMillis())
            } catch (e: IOException) {
                ImportResult.Unreadable
            }
        }
    }

    private suspend fun save(input: InputStream, title: String, kind: DocumentKind, capturedAt: Long): ImportResult {
        val limit = if (kind == DocumentKind.PDF) MAX_PDF_BYTES else MAX_TEXT_BYTES
        val copy = jobs.newFile()
        try {
            val digest = MessageDigest.getInstance("SHA-256")
            var size = 0L
            copy.outputStream().use { output ->
                val buffer = ByteArray(1 shl 16)
                while (true) {
                    currentCoroutineContext().ensureActive()
                    val n = input.read(buffer)
                    if (n < 0) break
                    size += n
                    if (size > limit) return ImportResult.TooLarge
                    digest.update(buffer, 0, n)
                    output.write(buffer, 0, n)
                }
                output.fd.sync() // The job must not survive a power cut without its file.
            }
            if (size == 0L) return ImportResult.Empty
            val hash = digest.digest().joinToString("") { "%02x".format(it) }
            return ImportResult.Accepted(jobs.enqueue(title, kind, capturedAt, hash, copy))
        } finally {
            copy.delete()
        }
    }

    private class About(val name: String, val changedAt: Long)

    private fun describe(uri: Uri): About {
        var name = uri.lastPathSegment.orEmpty()
        var changedAt = 0L
        content.query(uri, null, null, null, null)?.use { row ->
            if (row.moveToFirst()) {
                row.getColumnIndex(OpenableColumns.DISPLAY_NAME).takeIf { it >= 0 }?.let { name = row.getString(it) ?: name }
                row.getColumnIndex(DocumentsContract.Document.COLUMN_LAST_MODIFIED).takeIf { it >= 0 }?.let { changedAt = row.getLong(it) }
            }
        }
        return About(name, if (changedAt > 0) changedAt else System.currentTimeMillis())
    }

    companion object {
        /** What the file picker offers. Many apps do not know Markdown and call it `application/octet-stream`. */
        val MIME_TYPES = arrayOf("application/pdf", "text/plain", "text/markdown", "text/x-markdown", "application/octet-stream")

        private const val MAX_PDF_BYTES = 300L shl 20
        private const val MAX_TEXT_BYTES = 20L shl 20
        private const val MAX_TITLE = 120

        /** The name decides first, because many apps call Markdown files `application/octet-stream`. */
        internal fun kindOf(name: String, mime: String?): DocumentKind? = when (name.substringAfterLast('.', "").lowercase()) {
            "pdf" -> DocumentKind.PDF
            "md", "markdown" -> DocumentKind.MARKDOWN
            "txt" -> DocumentKind.TEXT
            else -> when (mime) {
                "application/pdf" -> DocumentKind.PDF
                "text/markdown", "text/x-markdown" -> DocumentKind.MARKDOWN
                "text/plain" -> DocumentKind.TEXT
                else -> null
            }
        }

        /** The first line that says something, without Markdown signs and not too long. */
        internal fun titleOf(text: String): String {
            val line = text.lineSequence().map { it.trim().trimStart('#', '-', '*', '>', ' ') }.firstOrNull { it.isNotBlank() }.orEmpty()
            val clean = line.filterNot { it.isISOControl() }
            if (clean.length <= MAX_TITLE) return clean
            val cut = clean.take(MAX_TITLE)
            return cut.substringBeforeLast(' ', cut.dropLastWhile { it.isHighSurrogate() }) + "…"
        }
    }
}
