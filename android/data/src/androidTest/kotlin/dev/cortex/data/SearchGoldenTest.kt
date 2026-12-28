package dev.cortex.data

import androidx.test.ext.junit.runners.AndroidJUnit4
import dev.cortex.retrieval.Chunker
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

/** Finds the same chunks as the Python reference, given the same vectors. From `cortex_ml/export/golden.py`. */
@RunWith(AndroidJUnit4::class)
class SearchGoldenTest {
    private fun JSONArray.floats() = FloatArray(length()) { getDouble(it).toFloat() }

    private fun JSONObject.longOrNull(name: String) = if (isNull(name)) null else getLong(name)

    @Test
    fun topTenIsAlike() = CortexDatabase.open(emptyFile()).use { database ->
        val golden = JSONObject(checkNotNull(javaClass.getResource("/search.json")).readText(Charsets.UTF_8))
        val space = database.library.vectorSpace("golden", 16)
        val chunker = Chunker(64, 16) { (it.codePointCount(0, it.length) + 3) / 4 }
        val documents = golden.getJSONArray("documents")
        var chunkId = 0L
        val ids = List(documents.length()) { i ->
            val row = documents.getJSONObject(i)
            val text = row.getString("text")
            val chunks = chunker.chunk(text)
            val vectors = row.getJSONArray("vectors")
            assertEquals(vectors.length(), chunks.size)
            val new = NewDocument(
                row.getString("title"), DocumentKind.of(row.getString("kind")), row.getLong("captured_at"), "$i", listOf(Page(text)),
            )
            database.library.add(new, chunks).also {
                database.library.addVectors(space, chunks.indices.associate { ++chunkId to vectors.getJSONArray(it).floats() })
            }
        }
        ids.drop(golden.getInt("kept")).forEach(database.library::delete)

        val queries = golden.getJSONArray("queries")
        for (i in 0 until queries.length()) {
            val query = queries.getJSONObject(i)
            val vector = query.optJSONArray("vector")?.floats()
            val kinds = query.getJSONArray("kinds")
            val filter = SearchFilter(
                query.longOrNull("from"), query.longOrNull("before"), List(kinds.length()) { DocumentKind.of(kinds.getString(it)) }.toSet(),
            )
            val hits = database.search.find(query.getString("text"), space.takeIf { vector != null }, vector, filter)
            val found = query.getJSONArray("found")
            assertEquals("Query $i: $query", List(found.length(), found::getLong), hits.map(SearchHit::chunkId))
            for (hit in hits) {
                assertEquals(hit.text, database.library.text(hit.documentId).substring(hit.start, hit.start + hit.text.length))
            }
        }
    }
}
