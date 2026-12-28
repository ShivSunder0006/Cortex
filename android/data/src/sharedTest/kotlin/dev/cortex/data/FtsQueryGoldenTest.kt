package dev.cortex.data

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test

/** Compares with `fts_query` in Python. The file comes from `cortex_ml/export/golden.py`. */
class FtsQueryGoldenTest {
    @Test
    fun queriesAreBuiltAlike() {
        val file = checkNotNull(javaClass.getResource("/queries.json")).readText(Charsets.UTF_8)
        val cases = JSONObject(file).getJSONArray("cases")
        for (i in 0 until cases.length()) {
            val case = cases.getJSONArray(i)
            val expected = if (case.isNull(1)) null else case.getString(1)
            assertEquals(expected, FtsQuery.from(case.getString(0)))
        }
    }
}
