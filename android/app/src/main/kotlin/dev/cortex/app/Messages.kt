package dev.cortex.app

import android.content.Context
import android.text.format.DateUtils
import dev.cortex.data.DocumentInfo
import dev.cortex.data.DocumentKind
import dev.cortex.data.Enqueued
import dev.cortex.indexing.ImportResult
import dev.cortex.indexing.IndexingEvent
import dev.cortex.indexing.PauseReason

fun ImportResult.message(): Int = when (this) {
    is ImportResult.Accepted -> if (enqueued is Enqueued.InLibrary) R.string.import_known else R.string.import_saved
    ImportResult.Unsupported -> R.string.import_unsupported
    ImportResult.TooLarge -> R.string.import_too_large
    ImportResult.Unreadable -> R.string.import_unreadable
    ImportResult.Empty -> R.string.import_empty
}

/** One message for all files. If something went wrong, that is said too. */
fun List<ImportResult>.message(context: Context): String {
    val (saved, refused) = partition { it is ImportResult.Accepted }
    val good = when (saved.size) {
        0 -> null
        1 -> context.getString(saved.single().message())
        else -> context.resources.getQuantityString(R.plurals.import_saved_many, saved.size, saved.size)
    }
    return listOfNotNull(good, refused.firstOrNull()?.let { context.getString(it.message()) }).joinToString(". ")
}

fun IndexingEvent.message(context: Context): String = when (this) {
    is IndexingEvent.Imported -> results.message(context)
    is IndexingEvent.Deleted -> context.getString(if (complete) R.string.document_deleted else R.string.document_delete_failed)
    is IndexingEvent.Turned -> context.getString(if (complete) R.string.turn_done else R.string.turn_failed)
}

fun PauseReason.message(): Int = when (this) {
    PauseReason.MEMORY -> R.string.paused_memory
    PauseReason.HEAT -> R.string.paused_heat
    PauseReason.BATTERY -> R.string.paused_battery
    PauseReason.STORAGE -> R.string.paused_storage
}

fun DocumentKind.label(): Int = when (this) {
    DocumentKind.PDF -> R.string.kind_pdf
    DocumentKind.NOTE -> R.string.kind_note
    DocumentKind.TEXT -> R.string.kind_text
    DocumentKind.MARKDOWN -> R.string.kind_markdown
    DocumentKind.WEB -> R.string.kind_web
}

fun DocumentKind.icon() = when (this) {
    DocumentKind.PDF -> Icons.Pdf
    DocumentKind.NOTE -> Icons.Note
    DocumentKind.TEXT, DocumentKind.MARKDOWN -> Icons.Text
    DocumentKind.WEB -> Icons.Web
}

fun date(context: Context, millis: Long): String =
    DateUtils.formatDateTime(context, millis, DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_ABBREV_MONTH)

fun DocumentInfo.about(context: Context): String = listOfNotNull(
    context.getString(kind.label()),
    if (kind == DocumentKind.PDF) context.resources.getQuantityString(R.plurals.pages, pages, pages) else null,
    date(context, capturedAt),
).joinToString(", ")
