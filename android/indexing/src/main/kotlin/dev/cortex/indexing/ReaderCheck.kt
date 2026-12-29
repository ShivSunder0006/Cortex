package dev.cortex.indexing

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.pdf.PdfDocument
import android.os.SystemClock
import dev.cortex.packs.Pack
import dev.cortex.packs.PackCheck
import dev.cortex.parser.DocumentParser
import dev.cortex.parser.FileKind
import dev.cortex.parser.PageState
import java.io.File

/** Lets the reader pack read two scanned pages, in the same process and the same way as for a real document. */
class ReaderCheck(private val context: Context) : PackCheck {
    override suspend fun run(pack: Pack, files: Map<String, File>): Long {
        val parser = DocumentParser(context) { files }
        check(parser.readsPictures) { "The pack has the files ${files.keys}" }
        val scan = File.createTempFile("reader-check", ".pdf", context.cacheDir)
        try {
            writeScan(scan, PAGES)
            // The first page also loads the models, so the time comes from the second one.
            val ends = mutableListOf<Long>()
            val failure = parser.read(scan, FileKind.PDF, 0) { page ->
                check(page.state == PageState.RECOGNIZED && WORDS.all { it in page.text }) { "A page was not read: ${page.state}" }
                ends += SystemClock.elapsedRealtime()
            }
            check(failure == null && ends.size == PAGES) { "Reading ended with $failure after ${ends.size} pages" }
            return ends[1] - ends[0]
        } finally {
            scan.delete()
        }
    }

    private companion object {
        const val PAGES = 2
        val WORDS = listOf("kiln", "1240")
    }
}

/** A picture that covers each page, as from a scanner, with as many lines as a letter. */
internal fun writeScan(file: File, pages: Int) {
    val picture = Bitmap.createBitmap(1190, 1684, Bitmap.Config.ARGB_8888)
    val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = 32f }
    Canvas(picture).apply {
        drawColor(Color.WHITE)
        repeat(30) { drawText("Fire the kiln slowly and hold it at 1240 degrees.", 120f, 160f + 48 * it, paint) }
    }
    val document = PdfDocument()
    try {
        repeat(pages) { i ->
            val page = document.startPage(PdfDocument.PageInfo.Builder(595, 842, i + 1).create())
            page.canvas.drawBitmap(picture, null, Rect(0, 0, 595, 842), null)
            document.finishPage(page)
        }
        file.outputStream().use(document::writeTo)
    } finally {
        document.close()
        picture.recycle()
    }
}
