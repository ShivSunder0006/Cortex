package dev.cortex.indexing

import android.content.ContentProvider
import android.content.ContentValues
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import java.io.File

/** Serves the files in `cache/other`. The time of change is always [CHANGED_AT]. */
class OtherApp : ContentProvider() {
    override fun onCreate() = true

    override fun query(uri: Uri, projection: Array<String>?, where: String?, args: Array<String>?, order: String?): Cursor {
        if (uri.lastPathSegment == "rude.pdf") throw IllegalStateException("No")
        return MatrixCursor(arrayOf(OpenableColumns.DISPLAY_NAME, DocumentsContract.Document.COLUMN_LAST_MODIFIED))
            .apply { addRow(arrayOf<Any?>(uri.lastPathSegment, CHANGED_AT)) }
    }

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor =
        ParcelFileDescriptor.open(File(folder(context!!), uri.lastPathSegment!!), ParcelFileDescriptor.MODE_READ_ONLY)

    override fun getType(uri: Uri) = "application/octet-stream"
    override fun insert(uri: Uri, values: ContentValues?) = null
    override fun update(uri: Uri, values: ContentValues?, where: String?, args: Array<String>?) = 0
    override fun delete(uri: Uri, where: String?, args: Array<String>?) = 0

    companion object {
        const val CHANGED_AT = 1_700_000_000_000L
        fun folder(context: android.content.Context) = File(context.cacheDir, "other").apply { mkdirs() }
        fun uri(name: String): Uri = Uri.parse("content://dev.cortex.indexing.test.files/$name")
    }
}
