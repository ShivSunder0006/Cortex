package dev.cortex.parser

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.os.IBinder
import android.os.ParcelFileDescriptor
import android.system.ErrnoException
import android.system.Os
import android.system.OsConstants
import android.system.StructPollfd
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.io.FileDescriptor
import java.io.IOException
import java.io.InputStream
import kotlin.coroutines.CoroutineContext

/**
 * Reads imported files in a process of their own, one at a time. A file can end that process, but not the app.
 *
 * @param models the files of the reader pack by their role, or null if pages that are pictures cannot be read
 */
class DocumentParser(context: Context, private val models: () -> Map<String, File>? = { null }) {
    private val context = context.applicationContext

    /** Reads a whole document at once, for small ones. */
    suspend fun parse(file: File, kind: FileKind): ParseResult = parse(file, kind, Limits.PAGE_MILLIS)

    internal suspend fun parse(file: File, kind: FileKind, pageMillis: Long): ParseResult {
        val pages = mutableListOf<ParsedPage>()
        val failure = read(file, kind, 0, 0, emptyMap(), pageMillis, pages::add)
        return if (failure == null) ParseResult.Success(cleanPages(pages, kind)) else ParseResult.Failure(failure)
    }

    /**
     * Hands over each page as soon as it is read. Together they still need [cleanPages].
     *
     * @param file a file of this app, not one that somebody else can still change
     * @param skip how many pages at the beginning are already known
     * @param onPage may throw, which ends the reading
     * @param readFrom pages before this one are not read as pictures, counted from 0
     * @param turns pages that a person has turned, counted from 0: how many quarters clockwise bring the top up, or -1 to find that out
     * @return null if everything was read
     */
    suspend fun read(file: File, kind: FileKind, skip: Int, readFrom: Int = 0, turns: Map<Int, Int> = emptyMap(), onPage: (ParsedPage) -> Unit): ParseFailure? =
        read(file, kind, skip, readFrom, turns, Limits.PAGE_MILLIS, onPage)

    /** If this phone can read pages that are pictures now. */
    val readsPictures get() = models()?.keys?.containsAll(PictureReader.ROLES) == true

    private suspend fun read(
        file: File,
        kind: FileKind,
        skip: Int,
        readFrom: Int,
        turns: Map<Int, Int>,
        pageMillis: Long,
        onPage: (ParsedPage) -> Unit,
    ): ParseFailure? = withContext(Dispatchers.IO) {
        val limit = if (kind == FileKind.PDF) Limits.PDF_BYTES else Limits.TEXT_BYTES
        when {
            file.length() > limit -> ParseFailure.TOO_LARGE
            file.length() == 0L -> ParseFailure.NOT_TEXT
            else -> oneAtATime.withLock { inOwnProcess(file, kind, skip, readFrom, turns, pageMillis, onPage) }
        }
    }

    private suspend fun inOwnProcess(
        file: File,
        kind: FileKind,
        skip: Int,
        readFrom: Int,
        turns: Map<Int, Int>,
        pageMillis: Long,
        onPage: (ParsedPage) -> Unit,
    ): ParseFailure? {
        val connection = Connection()
        try {
            val intent = Intent(context, ParserService::class.java)
            check(context.bindService(intent, connection, Context.BIND_AUTO_CREATE)) { "The parser is missing" }
            val binder = withTimeoutOrNull(START_MILLIS) { connection.binder.await() }
                ?: return ParseFailure.CRASHED
            val parser = IParser.Stub.asInterface(binder)
            val (fromParser, toApp) = ParcelFileDescriptor.createPipe()
            return fromParser.use {
                // Closing our copies right away matters: the pipe only ends when nobody can write to it anymore.
                toApp.use {
                    ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY).use { input ->
                        val numbers = turns.flatMap { (page, quarters) -> listOf(page, quarters) }.toIntArray()
                        val opened = if (kind == FileKind.PDF) openModels() else emptyArray()
                        try {
                            deletedFile().use { overflow -> parser.parse(input, kind.name, overflow, toApp, skip, pageMillis, opened, readFrom, numbers) }
                        } finally {
                            opened.forEach { it.close() }
                        }
                    }
                }
                receive(fromParser.fileDescriptor, pageMillis, onPage).also { runCatching { parser.exit() } }
            }
        } catch (e: android.os.RemoteException) {
            return ParseFailure.CRASHED
        } finally {
            withContext(NonCancellable) { connection.end() }
        }
    }

    /** @return nothing if the pack is not there, or was removed just now */
    private fun openModels(): Array<ParcelFileDescriptor> {
        val files = models() ?: return emptyArray()
        val opened = mutableListOf<ParcelFileDescriptor>()
        try {
            for (role in PictureReader.ROLES) {
                opened += ParcelFileDescriptor.open(files[role] ?: throw IOException(role), ParcelFileDescriptor.MODE_READ_ONLY)
            }
        } catch (e: IOException) {
            opened.forEach { it.close() }
            return emptyArray()
        }
        return opened.toTypedArray()
    }

    private suspend fun receive(pipe: FileDescriptor, pageMillis: Long, onPage: (ParsedPage) -> Unit): ParseFailure? {
        val silence = pageMillis * Limits.OPEN_FACTOR + GRACE_MILLIS
        return try {
            readFrames(PatientStream(pipe, silence, currentCoroutineContext()).buffered(), onPage)
        } catch (e: TimeoutException) {
            ParseFailure.TIMEOUT
        } catch (e: IOException) {
            ParseFailure.CRASHED
        }
    }

    /** It has no name anymore, so it disappears together with the process that uses it. */
    private fun deletedFile(): ParcelFileDescriptor {
        val file = File.createTempFile("parser", null, context.cacheDir)
        try {
            return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_WRITE)
        } finally {
            file.delete()
        }
    }

    private inner class Connection : ServiceConnection {
        val binder = CompletableDeferred<IBinder>()

        override fun onServiceConnected(name: ComponentName, service: IBinder) {
            binder.complete(service)
        }

        override fun onServiceDisconnected(name: ComponentName) = Unit

        /** Ends the process and waits for it, so that the next document cannot meet the old one. */
        @OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
        suspend fun end() {
            context.unbindService(this)
            if (!binder.isCompleted) return
            val service = binder.getCompleted()
            val died = CompletableDeferred<Unit>()
            try {
                service.linkToDeath({ died.complete(Unit) }, 0)
                IParser.Stub.asInterface(service).exit()
                withTimeoutOrNull(EXIT_MILLIS) { died.await() }
            } catch (_: android.os.RemoteException) {
                // Already gone.
            }
        }
    }

    private class TimeoutException : IOException()

    /** Reading from a pipe cannot be interrupted. This waits in short steps, and gives up when nothing comes. */
    private class PatientStream(
        private val pipe: FileDescriptor,
        private val silenceMillis: Long,
        private val coroutine: CoroutineContext,
    ) : InputStream() {
        private var totalWait = 0L

        override fun read(): Int {
            val one = ByteArray(1)
            return if (read(one, 0, 1) < 0) -1 else one[0].toInt() and 0xFF
        }

        override fun read(b: ByteArray, off: Int, len: Int): Int {
            var wait = 0L
            try {
                while (true) {
                    coroutine.ensureActive()
                    val poll = StructPollfd().apply {
                        fd = pipe
                        events = OsConstants.POLLIN.toShort()
                    }
                    if (Os.poll(arrayOf(poll), STEP_MILLIS) > 0) return Os.read(pipe, b, off, len).takeIf { it > 0 } ?: -1
                    wait += STEP_MILLIS
                    totalWait += STEP_MILLIS
                    if (wait > silenceMillis || totalWait > Limits.DOCUMENT_MILLIS) throw TimeoutException()
                }
            } catch (e: ErrnoException) {
                throw IOException(e)
            }
        }
    }

    private companion object {
        /** For the whole app: there is only one parser process. */
        val oneAtATime = Mutex()
        const val START_MILLIS = 20_000L
        const val EXIT_MILLIS = 5_000L
        const val GRACE_MILLIS = 5_000L
        const val STEP_MILLIS = 250
    }
}
