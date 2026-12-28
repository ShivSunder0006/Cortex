package dev.cortex.core

import android.content.Context
import android.util.Log
import dev.cortex.data.CortexDatabase
import dev.cortex.data.VectorSpace
import dev.cortex.llm.EncoderSession
import dev.cortex.llm.LlamaModel
import dev.cortex.llm.LlamaRuntime
import dev.cortex.llm.Pooling
import dev.cortex.packs.InstalledPack
import dev.cortex.retrieval.AnswerSpan
import dev.cortex.retrieval.ShortAnswers
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** Both models of the Core pack, loaded when they are first needed. Not for use from two threads at once. */
class LoadedCore internal constructor(private val context: Context, val installed: InstalledPack) : AutoCloseable {
    private val search = LlamaModel.load(context, installed.files.getValue("search"))
    private val vectors = search.newEncoderSession(MAX_TOKENS, LlamaRuntime.suggestedThreads, Pooling.CLS)
    private val borders = search.tokenize("") // [CLS] and [SEP]

    private class Answers(val head: SpanHead, val model: LlamaModel, val session: EncoderSession)

    // Only for questions. Making vectors for an import does not need it.
    private var answers: Answers? = null

    init {
        check(search.info.embeddingSize == installed.pack.dimensions) { "The search model does not fit its description" }
        check(borders.size == 2) { "Unknown word list" }
    }

    /** The meaning of a passage or a question. Of a text that is too long, the beginning counts, as in Python. */
    fun vector(text: String): FloatArray {
        val tokens = search.tokenize(text)
        return vectors.encode(if (tokens.size <= MAX_TOKENS) tokens else tokens.copyOf(MAX_TOKENS).also { it[MAX_TOKENS - 1] = borders[1] })
    }

    /** The best answer in a passage, or null if there is no word in it. @param passage joined (NFC) */
    fun span(question: String, passage: String): AnswerSpan? {
        val model = answers ?: openAnswers().also { answers = it }
        // CortexAnswer has the same word list, but not in its file.
        val pieces = search.tokenize(passage, addSpecial = false)
        val offsets = ShortAnswers.offsets(passage, pieces.map(search::tokenBytes))
        val windows = ShortAnswers.windows(borders[0], borders[1], search.tokenize(question, addSpecial = false), pieces, offsets)
        return ShortAnswers.bestSpan(passage, windows, windows.map { model.head.marks(model.session.encode(it.ids, unitLength = false)) })
    }

    private fun openAnswers(): Answers {
        val head = SpanHead.read(installed.files.getValue("answer-head"))
        val model = LlamaModel.load(context, installed.files.getValue("answer"))
        try {
            check(model.info.embeddingSize == head.size) { "The answer layer does not fit its model" }
            return Answers(head, model, model.newEncoderSession(ShortAnswers.MAX_TOKENS, LlamaRuntime.suggestedThreads, Pooling.NONE))
        } catch (e: Exception) {
            model.close()
            throw e
        }
    }

    override fun close() {
        answers?.run { session.close(); model.close() }
        answers = null
        vectors.close()
        search.close()
    }

    private companion object {
        const val MAX_TOKENS = 512
    }
}

/**
 * Gives the models of Core to whoever needs them, one after the other, in the order they ask. A question so waits for one
 * passage of an import at most. The models leave the memory when nobody needed them for a while.
 *
 * @param installed the active Core pack, or null
 */
class CoreModels(private val context: Context, private val database: CortexDatabase, private val installed: () -> InstalledPack?) {
    private val lock = Mutex()
    private var loaded: LoadedCore? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var closing: Job? = null

    /** A version that could not be loaded. It is not tried again until the app starts anew. */
    @Volatile
    private var broken: Int? = null

    /** The active pack, if it works. Reads the database. */
    fun active(): InstalledPack? = installed()?.takeIf { it.pack.version != broken }

    /** Where the vectors of the active pack are, or null if there is none yet. */
    fun space(): VectorSpace? = active()?.let { database.library.findVectorSpace(it.pack.embeddingSpace) }

    /** @return null if there is no working Core pack. Errors inside [block] are passed on */
    suspend fun <T> use(block: (LoadedCore) -> T): T? = lock.withLock {
        withContext(Dispatchers.Default) {
            closing?.cancel()
            try {
                open()?.let(block)
            } finally {
                closing = scope.launch {
                    delay(KEEP_MILLIS)
                    close()
                }
            }
        }
    }

    private fun open(): LoadedCore? {
        val pack = active()
        loaded?.let {
            if (it.installed.pack == pack?.pack) return it
            it.close()
            loaded = null
        }
        if (pack == null) return null
        return try {
            LoadedCore(context, pack).also { loaded = it }
        } catch (e: Exception) {
            Log.w("CortexCore", "Core ${pack.pack.version} could not be loaded", e)
            broken = pack.pack.version
            null
        }
    }

    /** Frees the memory, once the current work is done. */
    suspend fun close() = lock.withLock {
        loaded?.close()
        loaded = null
    }

    private companion object {
        const val KEEP_MILLIS = 60_000L
    }
}
