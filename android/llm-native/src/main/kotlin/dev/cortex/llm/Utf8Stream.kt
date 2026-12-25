package dev.cortex.llm

/**
 * Turns a stream of byte fragments into text without ever emitting half a character.
 *
 * A language model can split one emoji or Hindi letter across several tokens. Decoding each
 * token on its own would show replacement characters on screen.
 */
internal class Utf8Stream {
    private var pending = ByteArray(0)

    fun append(bytes: ByteArray): String {
        val all = pending + bytes
        val complete = completeLength(all)
        pending = all.copyOfRange(complete, all.size)
        return String(all, 0, complete, Charsets.UTF_8)
    }

    /** Text left over at the end. Only non-empty if the model stopped mid-character. */
    fun finish(): String = String(pending, Charsets.UTF_8).also { pending = ByteArray(0) }

    private fun completeLength(bytes: ByteArray): Int {
        // Walk back over at most three continuation bytes to the start of the last character.
        var start = bytes.size - 1
        while (start >= 0 && bytes.size - start < 4 && bytes[start].toInt() and 0xC0 == 0x80) start--
        if (start < 0) return bytes.size
        val lead = bytes[start].toInt() and 0xFF
        val expected = when {
            lead >= 0xF0 -> 4
            lead >= 0xE0 -> 3
            lead >= 0xC0 -> 2
            else -> 1
        }
        return if (bytes.size - start < expected) start else bytes.size
    }
}
