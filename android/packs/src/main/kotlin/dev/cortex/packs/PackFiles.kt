package dev.cortex.packs

import java.io.File
import java.io.InputStream
import java.security.MessageDigest

/**
 * The folder with the model files. Each has its checksum as its name, so versions can share files, and a file that is in
 * use is never overwritten. A file without the ending `.part` was complete and right when it got its name.
 */
internal class PackFiles(private val folder: File) {
    init {
        folder.mkdirs()
    }

    val freeBytes get() = folder.usableSpace

    fun file(file: PackFile) = File(folder, file.sha256)
    fun part(file: PackFile) = File(folder, "${file.sha256}.part")
    fun has(file: PackFile) = file(file).length() == file.bytes

    /** Bytes that are still missing. */
    fun missing(pack: Pack) = pack.files.distinctBy { it.sha256 }.sumOf { if (has(it)) 0 else it.bytes - part(it).length() }

    /** Gives a complete part its name if it is the right file. If not, it is deleted. */
    fun accept(file: PackFile): Boolean {
        val part = part(file)
        val right = part.length() == file.bytes && part.inputStream().use(::sha256) == file.sha256
        if (right) check(part.renameTo(file(file))) { "Could not keep a model file" } else part.delete()
        return right
    }

    fun keepOnly(packs: List<Pack>) {
        val names = packs.flatMap { it.files }.flatMap { listOf(file(it).name, part(it).name) }.toSet()
        folder.listFiles().orEmpty().filter { it.name !in names }.forEach(File::delete)
    }

    private fun sha256(input: InputStream): String {
        val digest = MessageDigest.getInstance("SHA-256")
        val buffer = ByteArray(1 shl 16)
        while (true) {
            val n = input.read(buffer)
            if (n < 0) break
            digest.update(buffer, 0, n)
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }
}
