package dev.cortex.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class FtsQueryTest {
    @Test
    fun `words are quoted and joined`() =
        assertEquals("\"glaze\" OR \"firing\"", FtsQuery.from("Glaze firing"))

    @Test
    fun `query syntax is neutralised`() =
        assertEquals("\"c\" OR \"notes\" OR \"near\" OR \"x\"", FtsQuery.from("C++ \"notes* NEAR(x)"))

    @Test
    fun `Hindi vowel signs stay inside the word`() =
        assertEquals("\"किताब\"", FtsQuery.from("किताब"))

    @Test
    fun `nothing to search for`() {
        assertNull(FtsQuery.from("  ?! "))
        assertNull(FtsQuery.from(""))
    }
}
