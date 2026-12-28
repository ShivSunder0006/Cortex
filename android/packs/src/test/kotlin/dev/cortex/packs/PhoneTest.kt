package dev.cortex.packs

import org.junit.Assert.assertEquals
import org.junit.Test

class PhoneTest {
    private val pack = Pack("core", 1, "", "", 384, 1, 1, 2500, listOf(PackFile("search", "a", 40_000_000, "a".repeat(64))), "")
    private val phone = Phone(ramMb = 2800, lowRam = false, is64Bit = true, freeBytes = 1L shl 30)

    @Test
    fun `what a phone can use`() {
        assertEquals(Fit.GOOD, phone.fit(pack))
        assertEquals(Fit.LITTLE_MEMORY, phone.copy(ramMb = 1900).fit(pack))
        assertEquals(Fit.LITTLE_MEMORY, phone.copy(lowRam = true).fit(pack))
        assertEquals(Fit.NO_SPACE, phone.copy(freeBytes = 120_000_000, ramMb = 1900).fit(pack))
        assertEquals(Fit.NOT_SUPPORTED, phone.copy(is64Bit = false).fit(pack))
    }
}
