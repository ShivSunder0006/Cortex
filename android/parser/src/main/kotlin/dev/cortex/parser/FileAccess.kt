package dev.cortex.parser

import android.system.ErrnoException
import android.system.Os
import com.tom_roush.pdfbox.io.MemoryUsageSetting
import com.tom_roush.pdfbox.io.RandomAccess
import com.tom_roush.pdfbox.io.RandomAccessRead
import com.tom_roush.pdfbox.io.ScratchFile
import java.io.EOFException
import java.io.FileDescriptor
import java.io.IOException
import java.io.InputStream

private inline fun <T> io(block: () -> T): T = try {
    block()
} catch (e: ErrnoException) {
    throw IOException(e)
}

private fun FileDescriptor.readBlock(target: ByteArray, position: Long): Int {
    var filled = 0
    while (filled < target.size) {
        val n = io { Os.pread(this, target, filled, target.size - filled, position + filled) }
        if (n <= 0) break
        filled += n
    }
    return filled
}

/** Reading at any position, as PdfBox wants it. */
internal abstract class Positioned : RandomAccessRead {
    protected var at = 0L
    private var closed = false

    /** Copies at least one byte. Only called with a position inside the file. */
    protected abstract fun copy(position: Long, target: ByteArray, offset: Int, length: Int): Int

    protected fun checkOpen() {
        if (closed) throw IOException("Already closed")
    }

    override fun read(): Int {
        val one = ByteArray(1)
        return if (read(one, 0, 1) < 0) -1 else one[0].toInt() and 0xFF
    }

    override fun read(b: ByteArray): Int = read(b, 0, b.size)

    override fun read(b: ByteArray, offset: Int, length: Int): Int {
        checkOpen()
        if (length == 0) return 0
        if (at >= length()) return -1
        var done = 0
        while (done < length && at < length()) {
            val n = copy(at, b, offset + done, minOf((length - done).toLong(), length() - at).toInt())
            done += n
            at += n
        }
        return done
    }

    override fun getPosition(): Long = at

    override fun seek(position: Long) {
        checkOpen()
        if (position < 0) throw IOException("Invalid position $position")
        at = position
    }

    override fun isClosed(): Boolean = closed

    override fun peek(): Int = read().also { if (it >= 0) at-- }

    override fun rewind(bytes: Int) = seek(at - bytes)

    override fun readFully(length: Int): ByteArray {
        // A damaged file can ask for far more than there is.
        if (length < 0 || length > length() - at) throw EOFException()
        return ByteArray(length).also { read(it) }
    }

    override fun isEOF(): Boolean = at >= length()

    override fun available(): Int = (length() - at).coerceIn(0, Int.MAX_VALUE.toLong()).toInt()

    override fun close() {
        closed = true
    }
}

/** The document itself. */
internal class Source(private val file: FileDescriptor) : Positioned() {
    private val size = io { Os.fstat(file).st_size }
    private val block = ByteArray(1 shl 16)
    private var blockStart = -1L

    override fun length() = size

    override fun copy(position: Long, target: ByteArray, offset: Int, length: Int): Int {
        val start = position - position % block.size
        if (start != blockStart) {
            blockStart = -1
            if (start + file.readBlock(block, start) <= position) throw EOFException()
            blockStart = start
        }
        val from = (position - start).toInt()
        val n = minOf(length, block.size - from)
        block.copyInto(target, offset, from, from + n)
        return n
    }
}

/**
 * Keeps what PdfBox buffers in a temporary file. PdfBox copies every stream when it opens a PDF, so a large scan would
 * otherwise fill the memory. The process cannot create files itself. The app hands it one that is already deleted.
 */
internal class Overflow(private val file: FileDescriptor) : ScratchFile(MemoryUsageSetting.setupMainMemoryOnly()) {
    private class Block(val bytes: ByteArray, var changed: Boolean)

    private val free = ArrayDeque<Int>()
    private var used = 0
    private val recent = object : LinkedHashMap<Int, Block>(CACHED_BLOCKS, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Int, Block>): Boolean {
            if (size <= CACHED_BLOCKS) return false
            if (eldest.value.changed) write(eldest.key, eldest.value.bytes)
            return true
        }
    }

    private fun write(number: Int, bytes: ByteArray) {
        var done = 0
        while (done < BLOCK) done += io { Os.pwrite(file, bytes, done, BLOCK - done, number.toLong() * BLOCK + done) }
    }

    private fun block(number: Int): Block = recent[number]
        ?: Block(ByteArray(BLOCK).also { file.readBlock(it, number.toLong() * BLOCK) }, false).also { recent[number] = it }

    private fun allocate(): Int {
        val number = free.removeLastOrNull() ?: used++
        if (number.toLong() * BLOCK >= Limits.OVERFLOW_BYTES) throw IOException("The document needs too much space")
        recent[number] = Block(ByteArray(BLOCK), true)
        return number
    }

    override fun createBuffer(): RandomAccess = Buffer()

    override fun createBuffer(input: InputStream): RandomAccess = Buffer().also { buffer ->
        val part = ByteArray(BLOCK)
        while (true) {
            val n = input.read(part)
            if (n < 0) break
            buffer.write(part, 0, n)
        }
        buffer.seek(0)
    }

    private inner class Buffer : Positioned(), RandomAccess {
        private var blocks = IntArray(1)
        private var blockCount = 0
        private var size = 0L

        override fun length() = size

        override fun copy(position: Long, target: ByteArray, offset: Int, length: Int): Int {
            val from = (position % BLOCK).toInt()
            val n = minOf(length, BLOCK - from)
            block(blocks[(position / BLOCK).toInt()]).bytes.copyInto(target, offset, from, from + n)
            return n
        }

        override fun write(b: Int) = write(byteArrayOf(b.toByte()), 0, 1)

        override fun write(b: ByteArray) = write(b, 0, b.size)

        override fun write(b: ByteArray, offset: Int, length: Int) {
            checkOpen()
            if (at > size) throw IOException("Cannot write after the end")
            var done = 0
            while (done < length) {
                val index = (at / BLOCK).toInt()
                if (index == blockCount) {
                    if (blockCount == blocks.size) blocks = blocks.copyOf(blockCount * 2)
                    blocks[blockCount++] = allocate()
                }
                val to = (at % BLOCK).toInt()
                val n = minOf(length - done, BLOCK - to)
                val block = block(blocks[index])
                b.copyInto(block.bytes, to, offset + done, offset + done + n)
                block.changed = true
                done += n
                at += n
                size = maxOf(size, at)
            }
        }

        override fun clear() {
            for (i in 0 until blockCount) {
                recent.remove(blocks[i])
                free += blocks[i]
            }
            blockCount = 0
            size = 0
            at = 0
        }

        override fun close() {
            if (!isClosed) clear()
            super.close()
        }
    }

    private companion object {
        const val BLOCK = 4096
        const val CACHED_BLOCKS = 2048
    }
}
