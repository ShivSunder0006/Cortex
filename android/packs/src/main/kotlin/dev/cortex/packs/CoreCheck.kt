package dev.cortex.packs

import android.content.Context
import dev.cortex.llm.LlamaModel
import dev.cortex.llm.LlamaRuntime
import dev.cortex.llm.Pooling
import java.io.File
import kotlin.math.abs
import kotlin.math.sqrt

/** Loads both models of Core and uses each once, as for a question. */
class CoreCheck(private val context: Context) : PackCheck {
    override suspend fun run(pack: Pack, files: Map<String, File>): Long {
        val head = files.getValue("answer-head")
        check(head.length() in 100..1_000_000) { "The answer layer has ${head.length()} bytes" }
        LlamaModel.load(context, files.getValue("search")).use { search ->
            LlamaModel.load(context, files.getValue("answer")).use { answer ->
                val question = search.tokenize("How hot is the kiln for stoneware?")
                check(question.size in 5..30) { "The word list gives ${question.size} pieces" }
                val passage = search.tokenize(PASSAGE).let { it.copyOf(minOf(it.size, 300)) }
                val threads = LlamaRuntime.suggestedThreads
                val vectors = search.newEncoderSession(512, threads)
                val spans = answer.newEncoderSession(384, threads, Pooling.NONE)
                try {
                    val vector = vectors.encode(question)
                    val length = sqrt(vector.sumOf { it.toDouble() * it })
                    check(vector.size == search.info.embeddingSize && abs(length - 1) < 0.01) { "Search vector of length $length" }
                    val marks = spans.encode(passage, unitLength = false)
                    check(marks.size == passage.size * answer.info.embeddingSize && marks.all(Float::isFinite)) { "Answer vectors" }
                    // The first use is slower, so the time comes from the second one.
                    val start = System.nanoTime()
                    vectors.encode(question)
                    repeat(PASSAGES) { spans.encode(passage, unitLength = false) }
                    return (System.nanoTime() - start) / 1_000_000
                } finally {
                    vectors.close()
                    spans.close()
                }
            }
        }
    }

    private companion object {
        /** So many are read for one question. */
        const val PASSAGES = 4
        val PASSAGE = "Fire the kiln slowly and hold it at 1,240 degrees for fifteen minutes before it cools down. ".repeat(20)
    }
}
