package dev.cortex.llm

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.concurrent.thread
import kotlin.math.sqrt

/**
 * Runs real models. Push them first with `scripts/push_test_models.py`; tests whose model is
 * missing are skipped, not passed.
 */
@RunWith(AndroidJUnit4::class)
class LlamaModelTest {
    private val context: Context = ApplicationProvider.getApplicationContext()

    private fun load(name: String): LlamaModel {
        val file = File("/data/local/tmp/cortex", name)
        assumeTrue("$name is not on this device", file.canRead())
        return LlamaModel.load(context, file)
    }

    private fun dot(a: FloatArray, b: FloatArray) = a.indices.sumOf { (a[it] * b[it]).toDouble() }

    @Test
    fun tokensTurnBackIntoTheSameText() = load(EMBEDDER).use { model ->
        for (text in listOf("Plain words.", "नमस्ते दुनिया", "emoji 👩‍💻 ok", "def f(x):\n    return x ** 2")) {
            assertEquals(text, model.detokenize(model.tokenize(text, addSpecial = false)))
        }
    }

    @Test
    fun splitAccentsGiveTheSameTokensAsJoinedOnes() = load(EMBEDDER).use { model ->
        assertArrayEquals(model.tokenize("caf\u00e9"), model.tokenize("cafe\u0301"))
    }

    @Test
    fun documentsCannotInjectControlTokens() = load(EMBEDDER).use { model ->
        val asData = model.tokenize("[SEP]", addSpecial = false)
        val asControl = model.tokenize("[SEP]", addSpecial = false, parseSpecial = true)
        assertEquals(1, asControl.size)
        assertFalse(asControl[0] in asData)
    }

    @Test
    fun relatedTextsAreCloserThanUnrelatedOnes() = load(EMBEDDER).use { model ->
        model.newEncoderSession(maxTokens = 128, threads = 2, pooling = Pooling.CLS).use { session ->
            fun embed(text: String) = session.encode(model.tokenize(text))
            val query = embed("How hot should a pottery kiln get?")
            assertEquals(model.info.embeddingSize, query.size)
            assertEquals(1.0, sqrt(dot(query, query)), 1e-4)
            val related = dot(query, embed("Porcelain is fired at around 1300 degrees Celsius."))
            val unrelated = dot(query, embed("The committee approved the annual travel budget."))
            assertTrue("related $related, unrelated $unrelated", related > unrelated)
        }
    }

    @Test
    fun repeatedEncodingGivesTheSameVector() = load(EMBEDDER).use { model ->
        model.newEncoderSession(maxTokens = 64, threads = 2, pooling = Pooling.CLS).use { session ->
            val tokens = model.tokenize("The same sentence twice")
            val first = session.encode(tokens)
            session.encode(model.tokenize("Something else in between"))
            assertArrayEquals(first, session.encode(tokens), 1e-6f)
        }
    }

    @Test
    fun withoutPoolingEveryTokenHasAVector() = load(ENCODER).use { model ->
        model.newEncoderSession(maxTokens = 64, threads = 2, pooling = Pooling.NONE).use { session ->
            val tokens = model.tokenize("Ada Lovelace wrote notes in London")
            assertEquals(tokens.size * model.info.embeddingSize, session.encode(tokens).size)
        }
    }

    /** The Core pack holds one word list, in the search model's file. */
    @Test
    fun answerModelWorksWithTheWordListOfTheSearchModel() {
        val question = "How hot should the kiln get? [SEP] Porcelain is fired at 1,300 degrees."
        val tokens = load(SEARCH_SMALL).use { it.tokenize(question) }
        fun vectors(name: String) = load(name).use { model ->
            model.newEncoderSession(maxTokens = 64, threads = 2, pooling = Pooling.NONE).use {
                it.encode(tokens, unitLength = false)
            }
        }
        assertArrayEquals(vectors(ANSWER), vectors(ANSWER_SHARED), 0f)
        load(ANSWER).use { assertArrayEquals(tokens, it.tokenize(question)) }
        load(ANSWER_SHARED).use { model ->
            assertThrows(IllegalStateException::class.java) { model.tokenize("text") }
            assertThrows(IllegalStateException::class.java) { model.detokenize(tokens) }
        }
    }

    @Test
    fun textThatIsTooLongIsRejected() = load(EMBEDDER).use { model ->
        model.newEncoderSession(maxTokens = 64, threads = 2, pooling = Pooling.CLS).use { session ->
            val tokens = model.tokenize("word ".repeat(200))
            assertThrows(IllegalStateException::class.java) { session.encode(tokens) }
        }
        Unit
    }

    @Test
    fun answersStreamInPieces() = load(GENERATOR).use { model ->
        model.newTextSession(contextSize = 256, threads = 2).use { session ->
            val prompt = model.tokenize("The capital of France is")
            val pieces = runBlocking { session.generate(prompt, maxNewTokens = 12).toList() }
            assertTrue("$pieces", pieces.size > 3)
            assertEquals(pieces, runBlocking { session.generate(prompt, maxNewTokens = 12).toList() })
        }
    }

    @Test
    fun cancelStopsWhileThePromptIsBeingRead() = load(GENERATOR).use { model ->
        model.newTextSession(contextSize = 4096, threads = 1).use { session ->
            val prompt = model.tokenize("word ".repeat(3000))
            val canceller = thread { Thread.sleep(200); session.cancel() }
            assertFalse(session.read(prompt))
            canceller.join()
            session.reset()
            assertTrue(session.read(model.tokenize("Usable again")))
        }
    }

    @Test
    fun unloadingReturnsMemory() {
        fun cycle() = load(EMBEDDER).use { model ->
            model.newEncoderSession(maxTokens = 128, threads = 2, pooling = Pooling.CLS).use {
                it.encode(model.tokenize("warm up"))
            }
        }
        repeat(3) { cycle() }
        val before = privateMemoryMb()
        repeat(10) { cycle() }
        val growth = privateMemoryMb() - before
        assertTrue("Grew by $growth MB over 10 loads", growth < 20)
    }

    @Test
    fun brokenFilesAreRejected() {
        val file = File(context.cacheDir, "broken.gguf").apply { writeBytes(ByteArray(4096) { it.toByte() }) }
        assertThrows(IllegalStateException::class.java) { LlamaModel.load(context, file) }
    }

    private fun privateMemoryMb(): Long =
        File("/proc/self/status").readLines().first { it.startsWith("RssAnon") }.filter(Char::isDigit).toLong() / 1024

    private companion object {
        const val EMBEDDER = "granite-embedding-small-f16.gguf"
        const val ENCODER = "ettin-encoder-17m-f16.gguf"
        const val SEARCH_SMALL = "granite-q4.gguf"
        const val ANSWER = "cortex-answer-q6.gguf"
        const val ANSWER_SHARED = "cortex-answer-q6-shared.gguf"
        const val GENERATOR = "SmolLM2-135M-Instruct-Q4_K_M.gguf"
    }
}
