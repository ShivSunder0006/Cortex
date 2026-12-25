package dev.cortex.llm

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class Utf8StreamTest {
    private val samples = listOf("plain text", "नमस्ते दुनिया", "naïve café", "ok 👩‍💻 done", "")

    @Test
    fun `every way of splitting gives the original text`() {
        for (sample in samples) {
            val bytes = sample.toByteArray()
            for (size in 1..5) {
                val stream = Utf8Stream()
                val out = StringBuilder()
                bytes.toList().chunked(size).forEach { out.append(stream.append(it.toByteArray())) }
                out.append(stream.finish())
                assertEquals("chunks of $size", sample, out.toString())
            }
        }
    }

    @Test
    fun `half a character is held back`() {
        val stream = Utf8Stream()
        val emoji = "👍".toByteArray()
        assertEquals("", stream.append(emoji.copyOfRange(0, 3)))
        assertEquals("👍", stream.append(emoji.copyOfRange(3, 4)))
    }

    @Test
    fun `broken bytes do not block later text`() {
        val stream = Utf8Stream()
        val text = stream.append(byteArrayOf(0x80.toByte(), 0x80.toByte(), 0x80.toByte(), 0x80.toByte())) +
            stream.append("ok".toByteArray())
        assertFalse(text.isEmpty())
        assertEquals("ok", text.takeLast(2))
    }
}
