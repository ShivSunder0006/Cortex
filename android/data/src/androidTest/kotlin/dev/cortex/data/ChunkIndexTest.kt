package dev.cortex.data

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ChunkIndexTest {
    private fun axis(i: Int) = FloatArray(8) { if (it == i) 1f else 0f }

    private fun index() = ChunkIndex.open(":memory:", 8).apply {
        add(1, "Kiln firing schedule for porcelain", axis(0), capturedAt = 100)
        add(2, "Sourdough starter feeding times", axis(1), capturedAt = 200)
        add(3, "Notes on ceramic glaze chemistry", axis(2), capturedAt = 300)
    }

    @Test
    fun extensionIsLoaded() = index().use {
        assertTrue(it.versions(), it.versions().contains("sqlite-vec v0.1.9"))
    }

    @Test
    fun agreementBetweenKeywordAndVectorWins() = index().use {
        val hits = it.search("porcelain firing", axis(0))
        assertEquals(1L, hits.first().chunkId)
        assertEquals(2.0 / 61, hits.first().score, 1e-9)
    }

    @Test
    fun vectorAloneStillFindsTheChunk() = index().use {
        assertEquals(2L, it.search("zzz", axis(1)).first().chunkId)
    }

    @Test
    fun dateFilterAppliesInsideVectorSearch() = index().use {
        val ids = it.search("zzz", axis(0), capturedAfter = 250).map(ChunkHit::chunkId)
        assertEquals(listOf(3L), ids)
    }

    @Test
    fun dateFilterAppliesToKeywordSearchToo() = index().use {
        val ids = it.search("porcelain", axis(2), capturedAfter = 250).map(ChunkHit::chunkId)
        assertEquals(listOf(3L), ids)
    }

    @Test
    fun hostileInputDoesNotBreakTheQuery() = index().use {
        for (input in listOf("", "\"", "a* OR (", "'; DROP TABLE chunk; --", "NEAR(", "👍")) it.search(input, axis(0))
        assertEquals(3L, it.counts().first)
    }

    @Test
    fun deleteLeavesNothingBehind() = index().use {
        it.delete(1)
        assertEquals(Triple(2L, 2L, 2L), it.counts())
        assertTrue(it.search("porcelain", axis(0)).none { hit -> hit.chunkId == 1L })
    }
}
