package dev.cortex.llm

/** Raw bindings to `cortex_llama.cpp`. Use [LlamaModel] and its sessions instead. */
internal object LlamaNative {
    init {
        System.loadLibrary("cortex_llama")
    }

    external fun nativeInit(libDir: ByteArray): Int
    external fun nativeSystemInfo(): ByteArray

    external fun nativeLoadModel(path: ByteArray, mmap: Boolean, repack: Boolean, wordsOnly: Boolean): Long
    external fun nativeFreeModel(model: Long)
    external fun nativeModelInfo(model: Long): LongArray
    external fun nativeModelDescription(model: Long): ByteArray

    external fun nativeNewSession(
        model: Long,
        nCtx: Int,
        nBatch: Int,
        nThreads: Int,
        pooling: Int,
        quantizedCache: Boolean,
    ): Long
    external fun nativeFreeSession(session: Long)
    external fun nativeCancel(session: Long)
    external fun nativeReset(session: Long)

    external fun nativeTokenize(model: Long, text: ByteArray, addSpecial: Boolean, parseSpecial: Boolean): IntArray
    external fun nativeTokenBytes(model: Long, token: Int): ByteArray

    external fun nativeDecode(session: Long, tokens: IntArray): Boolean
    external fun nativeSample(session: Long): Int
    external fun nativeEmbed(session: Long, tokens: IntArray, unitLength: Boolean): FloatArray
}
