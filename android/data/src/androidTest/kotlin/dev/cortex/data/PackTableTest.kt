package dev.cortex.data

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PackTableTest {
    private fun PackTable.states() = list().map { it.version to it.state }

    @Test
    fun theOldVersionStaysUntilTheNewOneWorks() = CortexDatabase.open(emptyFile()).use { database ->
        val packs = database.packs
        packs.want("core", 1, "one", anyNetwork = false)
        assertFalse("Not checked yet", packs.activate("core", 1, 5))
        assertTrue(packs.checking("core", 1))
        assertTrue(packs.activate("core", 1, 5))
        packs.want("core", 1, "again", anyNetwork = true)
        assertEquals("one", packs.list().single().manifest)

        packs.want("core", 2, "two", anyNetwork = false)
        packs.want("core", 3, "three", anyNetwork = true)
        assertEquals(listOf(1 to PackState.ACTIVE, 3 to PackState.WANTED), packs.states())
        assertTrue(packs.checking("core", 3))
        packs.failed("core", 3, "CHECK_FAILED")
        assertEquals(listOf(1 to PackState.ACTIVE, 3 to PackState.FAILED), packs.states())
        packs.want("core", 3, "three", anyNetwork = true)
        assertTrue(packs.checking("core", 3) && packs.activate("core", 3, 7))
        assertEquals(PackRow("core", 3, "three", PackState.ACTIVE, true, 7, null), packs.list().single())
        packs.remove("core")
        assertFalse("Removed during the check", packs.checking("core", 3))
    }

    @Test
    fun aCheckThatEndsTheAppIsTriedTwice() = CortexDatabase.open(emptyFile()).use { database ->
        val packs = database.packs
        packs.want("core", 1, "one", anyNetwork = false)
        repeat(2) {
            packs.checksInterrupted("CRASHED")
            assertEquals(PackState.WANTED, packs.list().single().state)
            packs.checking("core", 1)
        }
        packs.checksInterrupted("CRASHED")
        assertEquals("CRASHED", packs.list().single().failure)
    }

    @Test
    fun anOlderListIsRefused() = CortexDatabase.open(emptyFile()).use { database ->
        assertTrue(database.packs.saveSignedList(4, "four"))
        assertFalse(database.packs.saveSignedList(3, "three"))
        assertTrue(database.packs.saveSignedList(4, "four again"))
        assertEquals("four again", database.packs.signedList())
    }
}
