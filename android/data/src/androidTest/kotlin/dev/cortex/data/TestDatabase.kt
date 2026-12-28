package dev.cortex.data

import android.database.sqlite.SQLiteDatabase
import androidx.test.platform.app.InstrumentationRegistry
import dev.cortex.retrieval.Chunk
import java.io.File

/** An empty file in the cache folder of the test app. */
internal fun emptyFile(name: String = "test.db"): File =
    File(InstrumentationRegistry.getInstrumentation().targetContext.cacheDir, name).also(SQLiteDatabase::deleteDatabase)

internal fun document(text: String, title: String = "", kind: DocumentKind = DocumentKind.NOTE, capturedAt: Long = 0) =
    NewDocument(title, kind, capturedAt, contentHash = "$title/$text", listOf(Page(text)))

internal fun whole(text: String) = listOf(Chunk(0, text.length, text, heading = ""))
