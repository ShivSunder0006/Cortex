package dev.cortex.indexing

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.net.Uri
import android.util.Log
import dev.cortex.core.Answers
import dev.cortex.core.CoreModels
import dev.cortex.core.PassageVectors
import dev.cortex.data.CortexDatabase
import dev.cortex.packs.InstalledPack
import dev.cortex.packs.PackHost
import dev.cortex.parser.DocumentParser
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.launch
import java.io.File

/** Something that a person asked for has ended. */
sealed interface IndexingEvent {
    data class Imported(val results: List<ImportResult>) : IndexingEvent
    data class Deleted(val complete: Boolean) : IndexingEvent

    /** @param complete false if a page could not be read that way and keeps its old text */
    data class Turned(val complete: Boolean) : IndexingEvent
}

/** The library of this app and the work on it. There is one per process, get it with [Indexing.get]. */
class Indexing internal constructor(
    private val context: Context,
    file: File,
    phone: PhoneState = RealPhoneState(context),
    core: () -> InstalledPack? = { (context as? PackHost)?.packs?.active("core") },
    reader: () -> InstalledPack? = { (context as? PackHost)?.packs?.active("reader") },
) {
    val database = CortexDatabase.open(file)
    val importer = Importer(database.jobs, context.contentResolver)
    private val words = WordList(context)
    val models = CoreModels(context, database, core)
    val answers = Answers(database, models)
    private val vectors = PassageVectors(database, models)
    private val parser = DocumentParser(context) { reader()?.files }
    val indexer = Indexer(database, parser, words::count, phone, vectors) { mutableEvents.tryEmit(IndexingEvent.Turned(it)) }

    /** If pages that are pictures can be read now. */
    val readsPictures get() = parser.readsPictures

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var running: Job? = null
    private val mutableEvents = MutableSharedFlow<IndexingEvent>(extraBufferCapacity = 16, onBufferOverflow = BufferOverflow.DROP_OLDEST)
    val events: SharedFlow<IndexingEvent> = mutableEvents

    // These three run here and not in a screen, because turning the phone would end the work of a screen.

    fun importFiles(files: List<Uri>) = import { files.map { importer.file(it) } }

    fun saveNote(text: String) = import { listOf(importer.note(text)) }

    fun delete(documentId: Long) {
        scope.launch(Dispatchers.IO) {
            val complete = try {
                database.library.delete(documentId)
                true
            } catch (e: Exception) {
                Log.w("CortexIndexing", "Deleting failed: ${e.javaClass.name}")
                false
            }
            mutableEvents.emit(IndexingEvent.Deleted(complete))
        }
    }

    /** Reads a page again, turned the way a person says, see `Jobs.turn`. */
    fun turnPage(documentId: Long, number: Int, quarters: Int) {
        scope.launch(Dispatchers.IO) {
            database.jobs.turn(documentId, number, quarters)
            start()
        }
    }

    /** Call it when a new reader was installed. */
    fun readPicturesAgain() {
        database.jobs.readPicturesAgain()
        start()
    }

    private fun import(block: suspend () -> List<ImportResult>) {
        scope.launch {
            val results = block()
            start()
            mutableEvents.emit(IndexingEvent.Imported(results))
        }
    }

    /**
     * Works on what is waiting. Call it after an import and when the app starts. As long as the app is open this happens
     * right away. A job makes Android go on later, if the app gets closed before the end.
     */
    @Synchronized
    fun start() {
        if (running?.isActive == true) return
        running = scope.launch {
            if (!hasWork()) return@launch
            schedule()
            while (!indexer.run()) delay(RETRY_MILLIS)
        }.also { job ->
            // An import may have arrived just after the last look into the queue.
            job.invokeOnCompletion { if (it == null && hasWork()) start() }
        }
    }

    private fun hasWork() = database.jobs.next() != null || vectors.left() > 0

    internal fun schedule() {
        val job = JobInfo.Builder(JOB_ID, ComponentName(context, IndexJobService::class.java))
            .setRequiresBatteryNotLow(true)
            .setRequiresStorageNotLow(true)
            .build()
        context.getSystemService(JobScheduler::class.java).schedule(job)
    }

    companion object {
        private const val JOB_ID = 1
        private const val RETRY_MILLIS = 30_000L

        @Volatile
        private var instance: Indexing? = null

        /** A library of its own, for measurements. */
        fun open(context: Context, file: File, core: InstalledPack) = Indexing(context.applicationContext, file, { null }, core = { core })

        /** Opens the database the first time, so not on the main thread. */
        fun get(context: Context): Indexing = instance ?: synchronized(this) {
            instance ?: context.applicationContext.let { app ->
                Indexing(app, app.getDatabasePath("cortex.db").also { it.parentFile?.mkdirs() }).also { instance = it }
            }
        }
    }
}

/** Lets Android continue the work while the app is closed. Android may stop it at any time, and it then goes on later. */
class IndexJobService : JobService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var work: Job? = null

    override fun onStartJob(params: JobParameters): Boolean {
        work = scope.launch {
            val done = Indexing.get(this@IndexJobService).indexer.run()
            jobFinished(params, !done)
        }
        return true
    }

    /** @return true, so that Android tries again */
    override fun onStopJob(params: JobParameters): Boolean {
        work?.cancel()
        return true
    }
}
