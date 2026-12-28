package dev.cortex.llm

import android.content.Context
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import java.io.File
import java.text.Normalizer

/** How an encoder turns token vectors into its output. Values match `llama_pooling_type`. */
enum class Pooling(internal val id: Int) {
    /** Use what the model file asks for. */
    MODEL_DEFAULT(-1),

    /** One vector per token, for entity and answer-span heads. */
    NONE(0),
    MEAN(1),
    CLS(2),

    /** A relevance score, for rerankers. */
    RANK(4),
}

data class ModelInfo(
    val description: String,
    val sizeBytes: Long,
    val parameters: Long,
    val vocabularySize: Int,
    val embeddingSize: Int,
    val trainedContext: Int,
    val classOutputs: Int,
)

/** Loads the native libraries once per process. */
object LlamaRuntime {
    private var loadedBackends = 0

    /**
     * [cpuLibrary] forces one CPU library, for example `android_armv8.2_2`, to compare them in benchmarks.
     * A library that needs instructions the phone lacks crashes the process.
     */
    @Synchronized
    fun ensureLoaded(context: Context, cpuLibrary: String? = null) {
        if (loadedBackends > 0) return
        val folder = context.applicationInfo.nativeLibraryDir
        val libDir = if (cpuLibrary == null) folder else "$folder/libggml-cpu-$cpuLibrary.so"
        loadedBackends = LlamaNative.nativeInit(libDir.toByteArray())
        check(loadedBackends > 0) { "No CPU backend found in $libDir" }
    }

    /**
     * Leaves one core free. A thread on every core is much slower, because all threads wait for
     * the one that Android interrupts.
     */
    val suggestedThreads: Int = (Runtime.getRuntime().availableProcessors() - 1).coerceIn(1, 4)

    /** CPU features the selected backend is using, for example `DOTPROD = 1`. */
    fun systemInfo(): String = String(LlamaNative.nativeSystemInfo(), Charsets.UTF_8).trim()
}

/**
 * A model file in memory. Close every session before closing the model.
 *
 * @param mmap maps the file instead of copying it, so Android can drop its pages under pressure.
 * @param repack rearranges weights for faster maths, at the cost of a private copy in RAM that
 *   Android cannot reclaim. Which one wins on low-RAM phones is measured, not assumed.
 */
class LlamaModel private constructor(private val handle: Long) : AutoCloseable {
    private var closed = false

    val info: ModelInfo by lazy {
        val v = LlamaNative.nativeModelInfo(open())
        ModelInfo(
            description = String(LlamaNative.nativeModelDescription(handle), Charsets.UTF_8),
            sizeBytes = v[0],
            parameters = v[1],
            vocabularySize = v[2].toInt(),
            embeddingSize = v[3].toInt(),
            trainedContext = v[4].toInt(),
            classOutputs = v[5].toInt(),
        )
    }

    /**
     * Accents stored as separate characters, common in PDF text, are joined first (Unicode NFC).
     * The encoders were trained on joined characters and llama.cpp does not do this itself.
     *
     * @param parseSpecial only true for prompt templates we wrote. Never for user documents.
     */
    fun tokenize(text: String, addSpecial: Boolean = true, parseSpecial: Boolean = false): IntArray {
        val joined = Normalizer.normalize(text, Normalizer.Form.NFC)
        return LlamaNative.nativeTokenize(open(), joined.toByteArray(), addSpecial, parseSpecial)
    }

    fun detokenize(tokens: IntArray): String {
        val stream = Utf8Stream()
        return buildString {
            tokens.forEach { append(stream.append(LlamaNative.nativeTokenBytes(open(), it))) }
            append(stream.finish())
        }
    }

    fun newTextSession(
        contextSize: Int,
        threads: Int,
        batchSize: Int = 256,
        quantizedCache: Boolean = false,
    ): TextSession =
        TextSession(this, LlamaNative.nativeNewSession(open(), contextSize, batchSize, threads, TEXT, quantizedCache))

    fun newEncoderSession(maxTokens: Int, threads: Int, pooling: Pooling = Pooling.MODEL_DEFAULT): EncoderSession =
        EncoderSession(LlamaNative.nativeNewSession(open(), maxTokens, maxTokens, threads, pooling.id, false))

    /** The raw bytes of a token. One character can be split across several. */
    fun tokenBytes(token: Int): ByteArray = LlamaNative.nativeTokenBytes(open(), token)

    private fun open(): Long {
        check(!closed) { "The model is closed" }
        return handle
    }

    override fun close() {
        if (closed) return
        closed = true
        LlamaNative.nativeFreeModel(handle)
    }

    companion object {
        private const val TEXT = -2

        fun load(context: Context, file: File, mmap: Boolean = true, repack: Boolean = true): LlamaModel {
            require(file.canRead()) { "Cannot read ${file.name}" }
            LlamaRuntime.ensureLoaded(context)
            return LlamaModel(LlamaNative.nativeLoadModel(file.path.toByteArray(), mmap, repack, false))
        }

        /**
         * Loads only the word list, from a file with or without weights. It can [tokenize] and [detokenize].
         * Do not open sessions on it.
         */
        fun loadWords(context: Context, file: File): LlamaModel {
            require(file.canRead()) { "Cannot read ${file.name}" }
            LlamaRuntime.ensureLoaded(context)
            return LlamaModel(LlamaNative.nativeLoadModel(file.path.toByteArray(), false, false, true))
        }
    }
}

/** Generates text. One request at a time. */
class TextSession internal constructor(private val model: LlamaModel, private val handle: Long) : AutoCloseable {

    fun reset() = LlamaNative.nativeReset(handle)

    /** Reads tokens into the context. Returns false if cancelled. */
    fun read(tokens: IntArray): Boolean = LlamaNative.nativeDecode(handle, tokens)

    /** The most likely next token, or null at the end of the answer. */
    fun nextToken(): Int? = LlamaNative.nativeSample(handle).takeIf { it >= 0 }

    /** Safe to call from any thread, including while [read] is running. */
    fun cancel() = LlamaNative.nativeCancel(handle)

    /** Streams an answer. Stops at [maxNewTokens], at the end of the answer, or when cancelled. */
    fun generate(
        prompt: IntArray,
        maxNewTokens: Int,
        dispatcher: CoroutineDispatcher = Dispatchers.Default,
    ): Flow<String> = flow {
        reset()
        if (!read(prompt)) return@flow
        val text = Utf8Stream()
        for (i in 0 until maxNewTokens) {
            val token = nextToken() ?: break
            val piece = text.append(model.tokenBytes(token))
            if (piece.isNotEmpty()) emit(piece)
            if (i == maxNewTokens - 1 || !read(intArrayOf(token))) break
        }
        text.finish().takeIf { it.isNotEmpty() }?.let { emit(it) }
    }.flowOn(dispatcher)

    override fun close() = LlamaNative.nativeFreeSession(handle)
}

/** Runs an encoder model: search embeddings, per-token vectors or reranker scores. */
class EncoderSession internal constructor(private val handle: Long) : AutoCloseable {

    fun encode(tokens: IntArray, unitLength: Boolean = true): FloatArray =
        LlamaNative.nativeEmbed(handle, tokens, unitLength)

    override fun close() = LlamaNative.nativeFreeSession(handle)
}
