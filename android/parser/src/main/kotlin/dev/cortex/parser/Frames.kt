package dev.cortex.parser

import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream

/**
 * What the parser process sends back. The app does not trust it: a hostile file may have taken it over. So the app
 * checks every number before it uses it.
 */
internal class FrameWriter(output: OutputStream) {
    private val out = DataOutputStream(output.buffered())

    @Synchronized
    fun page(page: ParsedPage) {
        val bytes = page.text.toByteArray()
        out.writeByte(PAGE)
        out.writeByte(page.state.ordinal)
        out.writeInt(bytes.size)
        out.write(bytes)
        out.flush()
    }

    @Synchronized
    fun done() {
        out.writeByte(DONE)
        out.flush()
    }

    @Synchronized
    fun failure(reason: ParseFailure) {
        out.writeByte(FAILURE)
        out.writeByte(reason.ordinal)
        out.flush()
    }
}

/**
 * @return null at a normal end
 * @throws IOException if the other side stopped early or sent something that is not allowed
 */
internal fun readFrames(input: InputStream, onPage: (ParsedPage) -> Unit): ParseFailure? {
    val data = DataInputStream(input)
    var pages = 0
    var chars = 0L
    while (true) {
        when (data.readUnsignedByte()) {
            PAGE -> {
                val state = PageState.entries.getOrNull(data.readUnsignedByte()) ?: throw IOException("Unknown page state")
                val size = data.readInt()
                if (size !in 0..MAX_FRAME || ++pages > Limits.PAGES) throw IOException("Too much data")
                // Grows with what arrives, so an invented size cannot use up the memory.
                val bytes = data.readAtMost(size)
                val text = if (state.hasText) bytes.decodeToString() else ""
                chars += text.length
                if (chars > Limits.DOCUMENT_CHARS) throw IOException("Too much text")
                onPage(ParsedPage(text, state))
            }
            DONE -> return null
            FAILURE -> return ParseFailure.entries.getOrNull(data.readUnsignedByte()) ?: throw IOException("Unknown reason")
            else -> throw IOException("Unknown frame")
        }
    }
}

private fun InputStream.readAtMost(size: Int): ByteArray {
    val out = java.io.ByteArrayOutputStream(minOf(size, 1 shl 16))
    val buffer = ByteArray(1 shl 16)
    var left = size
    while (left > 0) {
        val n = read(buffer, 0, minOf(left, buffer.size))
        if (n < 0) throw java.io.EOFException()
        out.write(buffer, 0, n)
        left -= n
    }
    return out.toByteArray()
}

private const val PAGE = 1
private const val DONE = 2
private const val FAILURE = 3
private const val MAX_FRAME = 4 * Limits.TEXT_BYTES.toInt()
