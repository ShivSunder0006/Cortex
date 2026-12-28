package dev.cortex.data

import android.os.Build
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.util.Random

/**
 * Measures search at 1,000, 10,000 and 50,000 chunks. Results are in the log under CortexSpeed. It has no time limit,
 * because emulators say nothing about phones. The limit for the 3 GB phone is in `docs/plans/phase-3.md`.
 */
@RunWith(AndroidJUnit4::class)
class SearchSpeedTest {
    @Test
    fun measure() {
        val random = Random(5)
        // Words with very different frequencies, as in real text. The first ones appear in almost every chunk.
        fun word() = "word${(Math.exp(random.nextDouble() * Math.log(30_000.0))).toInt()}"
        fun text(words: Int) = List(words) { word() }.joinToString(" ")
        fun vector() = FloatArray(384) { random.nextGaussian().toFloat() / 19.6f }

        val file = emptyFile("speed.db")
        CortexDatabase.open(file).use { database ->
            val space = database.library.vectorSpace("speed", 384)
            var size = 0
            for (target in listOf(1_000, 10_000, 50_000)) {
                val started = System.nanoTime()
                // One transaction for many documents. Otherwise most of the time would go to filling the library.
                database.write { db ->
                    while (size < target) {
                        size++
                        db.run("INSERT INTO document VALUES (?, 'Log', 'note', ?, ?, 1)", size, size, "$size")
                        val text = text(150)
                        db.run("INSERT INTO chunk VALUES (?, ?, 1, 0, ?, '', ?)", size, size, text.length, text)
                        db.run("INSERT INTO chunk_fts(rowid, search_text) VALUES (?, ?)", size, text)
                        db.run("INSERT INTO ${space.table}(chunk_id, embedding) VALUES (?, vec_int8(?))", size, space.quantize(vector()))
                    }
                }
                val filled = (System.nanoTime() - started) / 1_000_000
                val half = SearchFilter(from = target / 2L)
                val questions = List(20) { text(8) to vector() }
                fun time(name: String, find: (String, FloatArray) -> List<SearchHit>) {
                    val ms = questions.map { (question, vector) ->
                        val start = System.nanoTime()
                        assertTrue(find(question, vector).isNotEmpty())
                        (System.nanoTime() - start) / 1e6
                    }.sorted()
                    Log.i(TAG, "${Build.MODEL} chunks=$target $name median=%.1f p95=%.1f ms".format(ms[10], ms[18]))
                }
                time("keyword") { q, _ -> database.search.find(q) }
                time("vector") { _, v -> database.search.find("", space, v) }
                time("both") { q, v -> database.search.find(q, space, v) }
                time("both, filtered to half") { q, v -> database.search.find(q, space, v, half) }
                Log.i(TAG, "${Build.MODEL} chunks=$target filled in $filled ms, file ${file.length() / 1_000_000} MB")
            }
        }
        emptyFile("speed.db")
    }

    private companion object {
        const val TAG = "CortexSpeed"
    }
}
