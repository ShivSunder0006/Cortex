package dev.cortex.parser

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.util.Log
import java.io.FileDescriptor
import java.io.IOException
import kotlin.math.roundToInt

/**
 * Reads pages that are pictures: Android draws the page, and the models of the reader pack read it. Runs only in the parser
 * process. Nothing is loaded before the first such page.
 *
 * @param models in the order of [ROLES]
 */
internal class PictureReader(private val pdf: FileDescriptor, private val models: Array<ParcelFileDescriptor>) : AutoCloseable {
    private var failed = false
    private var renderer: PdfRenderer? = null

    /**
     * @param index starts at 0
     * @param millis the time for the whole page
     * @param turn quarters clockwise that bring the top of the page up, or -1 to find that out
     * @return null if the page could not be read
     */
    fun read(index: Int, millis: Long, turn: Int): String? {
        val end = SystemClock.elapsedRealtime() + millis
        val renderer = renderer ?: start() ?: return null
        val bitmap = try {
            draw(renderer, index)
        } catch (e: RuntimeException) { // Android and PdfBox can disagree about damaged files.
            Log.w("CortexParser", "Page not drawn: ${e.javaClass.simpleName}")
            null
        } ?: return null
        try {
            return read(bitmap, end - SystemClock.elapsedRealtime(), turn)?.decodeToString()?.takeIf { it.isNotBlank() }
        } finally {
            bitmap.recycle()
        }
    }

    private fun start(): PdfRenderer? {
        if (failed) return null
        failed = true // Until everything has worked.
        System.loadLibrary("cortex_reader")
        if (!load(IntArray(models.size) { models[it].detachFd() })) {
            Log.w("CortexParser", "The reader does not load")
            return null
        }
        try {
            renderer = PdfRenderer(ParcelFileDescriptor.dup(pdf))
            failed = false
        } catch (e: IOException) {
            Log.w("CortexParser", "The PDF cannot be drawn")
        } catch (e: SecurityException) { // It has a password, or Android thinks so.
            Log.w("CortexParser", "The PDF cannot be drawn, it is locked")
        }
        return renderer
    }

    private fun draw(renderer: PdfRenderer, index: Int): Bitmap? {
        if (index >= renderer.pageCount) return null
        return renderer.openPage(index).use { page ->
            if (page.width <= 0 || page.height <= 0) return null
            val scale = LONG_SIDE.toDouble() / maxOf(page.width, page.height)
            fun side(points: Int) = (points * scale).roundToInt().coerceIn(MIN_SIDE, LONG_SIDE)
            Bitmap.createBitmap(side(page.width), side(page.height), Bitmap.Config.ARGB_8888).also {
                it.eraseColor(Color.WHITE)
                page.render(it, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
            }
        }
    }

    override fun close() {
        renderer?.close()
    }

    private external fun load(descriptors: IntArray): Boolean
    private external fun read(bitmap: Bitmap, millis: Long, turn: Int): ByteArray?

    companion object {
        /** The files of the reader pack, in the order in which the parser process gets them. */
        val ROLES = listOf("lines", "lines-weights", "en", "en-weights", "en-letters", "hi", "hi-weights", "hi-letters")

        /** An A4 page then has 190 dots per inch, as the pages of experiment J. */
        private const val LONG_SIDE = 2246
        private const val MIN_SIDE = 32
    }
}
