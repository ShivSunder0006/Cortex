package dev.cortex.parser

import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.Charset

/** Finds out how a text file is encoded. */
internal object PlainText {
    /** Null if it is not text. */
    fun decode(bytes: ByteArray): String? {
        val text = when {
            bytes.startsWith(0xEF, 0xBB, 0xBF) -> strict(bytes, Charsets.UTF_8) ?: String(bytes, Charsets.UTF_8)
            bytes.startsWith(0xFF, 0xFE) || zeros(bytes, 1) -> String(bytes, Charsets.UTF_16LE)
            bytes.startsWith(0xFE, 0xFF) || zeros(bytes, 0) -> String(bytes, Charsets.UTF_16BE)
            // Old Windows files. Every file can be decoded like this, so it comes last.
            else -> strict(bytes, Charsets.UTF_8) ?: String(bytes, Charset.forName("windows-1252"))
        }.removePrefix("\uFEFF")
        val strange = text.count { it == '\uFFFD' || (it < ' ' && it !in "\t\n\r\u000C") }
        return text.takeIf { strange * 100L <= text.length }
    }

    private fun strict(bytes: ByteArray, charset: Charset): String? = try {
        charset.newDecoder().decode(ByteBuffer.wrap(bytes)).toString()
    } catch (_: CharacterCodingException) {
        null
    }

    /** UTF-16 without a mark: in most languages with spaces, many of the high bytes are zero. */
    private fun zeros(bytes: ByteArray, offset: Int): Boolean {
        val sample = minOf(bytes.size, 4096) / 2
        if (sample < 2) return false
        val here = (0 until sample).count { bytes[2 * it + offset] == 0.toByte() }
        val other = (0 until sample).count { bytes[2 * it + 1 - offset] == 0.toByte() }
        return here * 10 > sample && other == 0
    }

    private fun ByteArray.startsWith(vararg start: Int) =
        size >= start.size && start.indices.all { this[it] == start[it].toByte() }
}
