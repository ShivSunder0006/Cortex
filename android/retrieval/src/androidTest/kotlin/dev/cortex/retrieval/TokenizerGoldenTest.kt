package dev.cortex.retrieval

import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import dev.cortex.llm.LlamaModel
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * The app's word list against the original tokenizer. Skipped, not passed, if the two files are not on the device:
 * `scripts/push_test_models.py` copies them.
 */
@RunWith(AndroidJUnit4::class)
class TokenizerGoldenTest {
    @Test
    fun tokensPlacesAndChunksAreAlike() {
        val folder = File("/data/local/tmp/cortex")
        val golden = File(folder, "tokens.jsonl")
        val list = File(folder, "core-words.gguf")
        assumeTrue("Files are missing", golden.canRead() && list.canRead())
        var texts = 0
        var documents = 0
        LlamaModel.loadWords(ApplicationProvider.getApplicationContext(), list).use { words ->
            fun tokens(text: String) = words.tokenize(text, addSpecial = false)
            golden.forEachLine { line ->
                val row = JSONObject(line)
                if (row.has("document")) {
                    checkChunks(row) { tokens(it).size }
                    documents++
                } else {
                    val text = row.getString("text")
                    val ids = tokens(text)
                    assertArrayEquals(text, row.getJSONArray("ids").ints(), ids)
                    val places = ShortAnswers.offsets(text, ids.map(words::tokenBytes))
                    assertEquals(text, row.getJSONArray("offsets").arrays().map { it.getInt(0) until it.getInt(1) }, places)
                    texts++
                }
            }
        }
        assertEquals(10_000, texts)
        assertEquals(317, documents)
    }
}
