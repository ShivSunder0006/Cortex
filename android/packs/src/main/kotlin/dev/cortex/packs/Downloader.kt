package dev.cortex.packs

import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/**
 * Loads files with Android's own HTTP client, which is enough here and costs no space.
 * Whoever controls the network can only stop it: the list is signed and holds the checksum of each file.
 */
internal class Downloader(private val baseUrl: String) {
    suspend fun small(name: String, maxBytes: Int): ByteArray = connect(name, 0) { connection ->
        if (connection.responseCode != HttpURLConnection.HTTP_OK) throw PackException(PackFailure.SERVER)
        val content = connection.inputStream.use { input ->
            val buffer = java.io.ByteArrayOutputStream()
            input.copyLimited(maxBytes + 1L) { bytes, n -> buffer.write(bytes, 0, n) }
            buffer.toByteArray()
        }
        if (content.size > maxBytes) throw PackException(PackFailure.SERVER)
        content
    }

    /** Continues [part] where it ends. Returns when it has all bytes. An [IOException] means that trying again makes sense. */
    suspend fun file(file: PackFile, part: File, onBytes: (Long) -> Unit) {
        if (part.length() > file.bytes) part.delete()
        val start = part.length()
        if (start == file.bytes) return
        connect(file.path, start) { connection ->
            val append = when (connection.responseCode) {
                // Only if the server really goes on at our place.
                HttpURLConnection.HTTP_PARTIAL -> connection.getHeaderField("Content-Range").orEmpty().startsWith("bytes $start-")
                HttpURLConnection.HTTP_OK -> false // It does not know how to continue, so it begins again.
                in 500..599 -> throw IOException("Server error")
                else -> throw PackException(PackFailure.SERVER)
            }
            if (!append && connection.responseCode == HttpURLConnection.HTTP_PARTIAL) throw PackException(PackFailure.SERVER)
            FileOutputStream(part, append).use { output ->
                var size = if (append) start else 0
                connection.inputStream.use { input ->
                    // One byte more than expected would show that it is another file.
                    input.copyLimited(file.bytes - size + 1) { bytes, n ->
                        output.write(bytes, 0, n)
                        size += n
                        onBytes(size)
                    }
                }
                output.fd.sync()
                if (size < file.bytes) throw IOException("The connection ended early")
            }
        }
    }

    private suspend fun <T> connect(name: String, start: Long, block: suspend (HttpURLConnection) -> T): T = withContext(Dispatchers.IO) {
        val connection = URL("${baseUrl.trimEnd('/')}/$name").openConnection() as HttpURLConnection
        connection.connectTimeout = TIMEOUT
        connection.readTimeout = TIMEOUT
        connection.useCaches = false
        // Packed answers would not fit the places we ask for.
        connection.setRequestProperty("Accept-Encoding", "identity")
        if (start > 0) connection.setRequestProperty("Range", "bytes=$start-")
        coroutineScope {
            // Waiting for the network cannot be cancelled, but the connection can be closed.
            val closer = launch(start = CoroutineStart.UNDISPATCHED) {
                try {
                    awaitCancellation()
                } finally {
                    connection.disconnect()
                }
            }
            try {
                block(connection)
            } catch (e: IOException) {
                ensureActive()
                throw e
            } finally {
                closer.cancel()
            }
        }
    }

    private companion object {
        const val TIMEOUT = 20_000
    }
}

/** Copies at most [limit] bytes. */
internal suspend fun java.io.InputStream.copyLimited(limit: Long, write: (ByteArray, Int) -> Unit) {
    val buffer = ByteArray(1 shl 16)
    var left = limit
    while (left > 0) {
        kotlinx.coroutines.currentCoroutineContext().ensureActive()
        val n = read(buffer, 0, minOf(left, buffer.size.toLong()).toInt())
        if (n < 0) break
        write(buffer, n)
        left -= n
    }
}
