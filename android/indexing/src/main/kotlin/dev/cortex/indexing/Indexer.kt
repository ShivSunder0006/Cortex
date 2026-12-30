package dev.cortex.indexing

import android.os.SystemClock
import android.util.Log
import dev.cortex.core.PassageVectors
import dev.cortex.data.CortexDatabase
import dev.cortex.data.DocumentKind
import dev.cortex.data.IndexJob
import dev.cortex.data.NewDocument
import dev.cortex.data.Page
import dev.cortex.parser.DocumentParser
import dev.cortex.parser.FileKind
import dev.cortex.parser.PageState
import dev.cortex.parser.ParseFailure
import dev.cortex.parser.ParsedPage
import dev.cortex.parser.cleanPages
import dev.cortex.retrieval.Chunker
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

sealed interface IndexerState {
    data object Idle : IndexerState

    /** @param pages how many are read so far */
    data class Working(val jobId: Long, val title: String, val pages: Int) : IndexerState
    /** Everything is imported and found by its words. @param left passages that search by meaning does not know yet */
    data class Preparing(val left: Int) : IndexerState
    data class Paused(val reason: PauseReason) : IndexerState
}

/**
 * Turns waiting imports into documents, one after the other. It can be stopped at any moment: pages are saved in small
 * batches, and the document appears in one step.
 *
 * @param onTurned called after pages that a person has turned were read again, with false if one of them could not be read
 */
class Indexer internal constructor(
    private val database: CortexDatabase,
    private val parser: DocumentParser,
    private val count: (String) -> Int,
    private val phone: PhoneState,
    private val vectors: PassageVectors,
    private val onTurned: (Boolean) -> Unit = {},
) {
    private val jobs = database.jobs
    private val oneAtATime = Mutex()
    private val mutableState = MutableStateFlow<IndexerState>(IndexerState.Idle)
    val state: StateFlow<IndexerState> = mutableState

    private class PauseException(val reason: PauseReason) : Exception()
    private class RemovedException : Exception()
    private class EnoughException : Exception()

    /** @return true if nothing is waiting anymore, false if the phone needs a break */
    suspend fun run(): Boolean = oneAtATime.withLock {
        withContext(Dispatchers.Default) {
            var working: IndexJob? = null
            try {
                while (true) {
                    val job = jobs.next()
                    val left = if (job == null) vectors.left() else 0
                    if (job == null && left == 0) break
                    phone.pause()?.let { throw PauseException(it) }
                    if (job == null) {
                        // A short step, so that a new import does not have to wait.
                        mutableState.value = IndexerState.Preparing(left)
                        working = null
                        vectors.work()
                        continue
                    }
                    working = job
                    try {
                        work(job)
                    } catch (e: PauseException) {
                        throw e
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: RemovedException) {
                        // Somebody cancelled this import. Go on with the next one.
                    } catch (e: Exception) {
                        // One document must not block the queue. Only the type is logged, a message could quote the text.
                        Log.w("CortexIndexer", "Import ${job.id} failed: ${e.javaClass.name}")
                        fail(job, ParseFailure.CRASHED)
                    }
                }
                mutableState.value = IndexerState.Idle
                true
            } catch (e: PauseException) {
                working?.let { jobs.paused(it.id) }
                mutableState.value = IndexerState.Paused(e.reason)
                false
            } catch (e: CancellationException) {
                working?.let { jobs.paused(it.id) }
                mutableState.value = IndexerState.Idle
                throw e
            }
        }
    }

    private fun fail(job: IndexJob, reason: ParseFailure) {
        jobs.failed(job.id, reason.name)
        if (job.onlyTurned) onTurned(false)
    }

    private suspend fun work(job: IndexJob) {
        // The app itself died again and again at the same place, so this document must not get another chance.
        if (job.attempts >= MAX_ATTEMPTS) return fail(job, ParseFailure.CRASHED)
        jobs.started(job.id)
        val kind = if (job.kind == DocumentKind.PDF) FileKind.PDF else FileKind.TEXT
        var unread = 0
        if (job.onlyTurned) {
            val waiting = jobs.turns(job.contentHash).filterValues { it.waiting }
            unread = waiting.count { (number, turn) -> !readTurned(job, number, turn.quarters) }
            if (unread == waiting.size) return fail(job, ParseFailure.DAMAGED)
        } else {
            readPages(job, kind)?.let { return fail(job, it) }
        }

        val pages = cleanPages(jobs.pages(job.id).map { (text, state) -> ParsedPage(text, PageState.valueOf(state)) }, kind)
        val coroutine = currentCoroutineContext()
        val chunks = Chunker { text ->
            coroutine.ensureActive()
            count(text)
        }.chunk(pages.joinToString("") { it.text })
        val document = NewDocument(
            job.title, job.kind, job.capturedAt, job.contentHash,
            pages.map { Page(it.text, if (it.state == PageState.RECOGNIZED) PICTURE_READER else kind.name.lowercase(), it.state.name) },
        )
        if (jobs.finish(job.id, document, chunks) != null && job.onlyTurned) onTurned(unread == 0)
    }

    /** @param number starts at 1. @return false if the page could not be read that way. It then keeps its old text */
    private suspend fun readTurned(job: IndexJob, number: Int, quarters: Int): Boolean {
        mutableState.value = IndexerState.Working(job.id, job.title, number - 1)
        var page: ParsedPage? = null
        try {
            parser.read(jobs.file(job.contentHash), FileKind.PDF, number - 1, turns = mapOf(number - 1 to quarters)) {
                page = it
                throw EnoughException()
            }
        } catch (e: EnoughException) {
            // The other pages are already known.
        }
        val read = page?.takeIf { it.state == PageState.RECOGNIZED }
        if (!jobs.turned(job.id, number, read?.let { it.text to it.state.name })) throw RemovedException()
        return read != null
    }

    /** Goes on after the pages that are already saved. */
    private suspend fun readPages(job: IndexJob, kind: FileKind): ParseFailure? {
        val file = jobs.file(job.contentHash)
        val turns = jobs.turns(job.contentHash).entries.associate { (number, turn) -> number - 1 to turn.quarters }
        var saved = jobs.pageCount(job.id)
        if (kind == FileKind.TEXT && saved > 0) return null
        var lost = 0
        var readFrom = 0
        var stoppedByPicture = 0
        while (true) {
            val waiting = mutableListOf<Pair<String, String>>()
            var lastSave = SystemClock.elapsedRealtime()
            fun save() {
                if (waiting.isEmpty()) return
                if (!jobs.addPages(job.id, saved, waiting)) throw RemovedException()
                saved += waiting.size
                waiting.clear()
                lastSave = SystemClock.elapsedRealtime()
                mutableState.value = IndexerState.Working(job.id, job.title, saved)
            }
            mutableState.value = IndexerState.Working(job.id, job.title, saved)
            val failure = parser.read(file, kind, saved, readFrom, turns) { page ->
                waiting += page.text to page.state.name
                if (waiting.size >= BATCH_PAGES || SystemClock.elapsedRealtime() - lastSave > BATCH_MILLIS) {
                    save()
                    phone.pause()?.let { throw PauseException(it) }
                }
            }
            save()
            // One page that hangs or needs too much memory must not cost the others. It is marked, and reading goes on.
            val oneBadPage = failure == ParseFailure.TIMEOUT || failure == ParseFailure.CRASHED
            if (oneBadPage && parser.readsPictures && kind == FileKind.PDF && readFrom <= saved) {
                // Reading a picture needs the most time and memory. Without it, the page is still shown as one.
                readFrom = if (++stoppedByPicture > MAX_LOST_PAGES) Int.MAX_VALUE else saved + 1
                continue
            }
            if (!oneBadPage || saved == 0 || ++lost > MAX_LOST_PAGES) return failure
            if (!jobs.addPages(job.id, saved++, listOf("" to PageState.DAMAGED.name))) throw RemovedException()
        }
    }

    private companion object {
        const val MAX_ATTEMPTS = 5
        const val MAX_LOST_PAGES = 5

        /** For `page.read_by`, so that these pages can be read again with a better model. */
        const val PICTURE_READER = "ppocrv5-mobile"
        const val BATCH_PAGES = 25
        const val BATCH_MILLIS = 1_000L
    }
}
