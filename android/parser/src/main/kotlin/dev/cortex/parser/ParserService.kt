package dev.cortex.parser

import android.app.Service
import android.content.Intent
import android.os.ParcelFileDescriptor
import android.os.Process
import android.system.Os
import android.util.Log
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import kotlin.concurrent.thread

/** Reads one file from somebody else and then ends. It has no permissions and only the files it is handed. */
class ParserService : Service() {
    private val binder = object : IParser.Stub() {
        override fun parse(
            input: ParcelFileDescriptor,
            kind: String,
            overflow: ParcelFileDescriptor,
            output: ParcelFileDescriptor,
            skip: Int,
            pageMillis: Long,
            models: Array<ParcelFileDescriptor>,
            readFrom: Int,
            turns: IntArray,
        ) {
            // Deeply nested PDFs need a large stack. An endless one still ends in an error that is caught.
            Thread(null, { work(input, FileKind.valueOf(kind), overflow, output, skip, pageMillis, models, readFrom, turns.toList().chunked(2).associate { (page, quarters) -> page to quarters }) }, "parser", STACK_BYTES).start()
        }

        override fun exit() = endProcess()
    }

    @Volatile
    private var millisLeft = Long.MAX_VALUE

    override fun onCreate() {
        super.onCreate()
        check(Process.isIsolated()) { "Files must not be parsed in a process with access to the app" }
        PDFBoxResourceLoader.init(this)
    }

    override fun onBind(intent: Intent) = binder

    /** Also happens when the app itself was stopped in the middle. Nobody waits for the rest then. */
    override fun onUnbind(intent: Intent): Boolean {
        endProcess()
        return false
    }

    private fun work(
        input: ParcelFileDescriptor,
        kind: FileKind,
        overflow: ParcelFileDescriptor,
        output: ParcelFileDescriptor,
        skip: Int,
        pageMillis: Long,
        models: Array<ParcelFileDescriptor>,
        readFrom: Int,
        turns: Map<Int, Int>,
    ) = ParcelFileDescriptor.AutoCloseOutputStream(output).use { stream ->
        val frames = FrameWriter(stream)
        millisLeft = pageMillis * Limits.OPEN_FACTOR
        thread(isDaemon = true) {
            while (millisLeft > 0) {
                Thread.sleep(CHECK_MILLIS)
                millisLeft -= CHECK_MILLIS // May miss a reset once. The limit is then only a little shorter.
            }
            runCatching { frames.failure(ParseFailure.TIMEOUT) }
            endProcess()
        }
        try {
            when (kind) {
                FileKind.TEXT -> readText(input, frames)
                FileKind.PDF -> PictureReader(input.fileDescriptor, models).use { pictures ->
                    PdfReader.read(
                        input.fileDescriptor,
                        overflow.fileDescriptor,
                        skip,
                        progress = { millisLeft = pageMillis },
                        picture = { i -> if (models.isEmpty() || i < readFrom) null else pictures.read(i, pageMillis * 4 / 5, turns[i] ?: -1) },
                        page = frames::page,
                    )
                }
            }
            frames.done()
        } catch (e: ParseException) {
            frames.failure(e.reason)
        } catch (e: OutOfMemoryError) {
            frames.failure(ParseFailure.CRASHED)
        } catch (e: Throwable) {
            // Whatever a hostile file causes must not show up as a crash of the app.
            Log.w("CortexParser", "Unreadable file: ${e.javaClass.simpleName}")
            runCatching { frames.failure(ParseFailure.DAMAGED) }
        } finally {
            millisLeft = Long.MAX_VALUE
        }
        Unit
    }

    private fun endProcess() = Process.killProcess(Process.myPid())

    private fun readText(input: ParcelFileDescriptor, frames: FrameWriter) {
        if (Os.fstat(input.fileDescriptor).st_size > Limits.TEXT_BYTES) throw ParseException(ParseFailure.TOO_LARGE)
        val bytes = ParcelFileDescriptor.AutoCloseInputStream(input).use { it.readBytes() }
        val text = PlainText.decode(bytes) ?: throw ParseException(ParseFailure.NOT_TEXT)
        frames.page(ParsedPage(text, PageState.TEXT))
    }

    private companion object {
        const val STACK_BYTES = 8L shl 20
        const val CHECK_MILLIS = 100L
    }
}
