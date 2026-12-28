package dev.cortex.packs

import java.io.Closeable
import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread

/** A small web server with the faults that real ones and real networks have. */
class TestServer : Closeable {
    private val socket = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    val url = "http://127.0.0.1:${socket.localPort}"

    @Volatile var files = mapOf<String, ByteArray>()

    /** Closes each connection after so many bytes of content. */
    @Volatile var cutAfter = Int.MAX_VALUE
    @Volatile var canContinue = true
    @Volatile var bytesPerSecond = Int.MAX_VALUE

    /** Status for every request, instead of an answer. */
    @Volatile var status: Int? = null

    /** What was asked for, with the place to continue at. */
    val requests = CopyOnWriteArrayList<Pair<String, Int>>()

    init {
        thread(isDaemon = true) {
            while (!socket.isClosed) {
                val client = try { socket.accept() } catch (e: IOException) { break }
                thread(isDaemon = true) {
                    try { client.use(::answer) } catch (e: IOException) { /* The other side has gone. */ }
                }
            }
        }
    }

    private fun answer(client: Socket) {
        val lines = generateSequence(client.getInputStream().bufferedReader()::readLine).takeWhile { it.isNotEmpty() }.toList()
        val name = lines.firstOrNull()?.split(' ')?.getOrNull(1)?.removePrefix("/") ?: return
        val range = lines.firstOrNull { it.startsWith("Range:", ignoreCase = true) }
        val start = range?.takeIf { canContinue }?.substringAfter("bytes=")?.substringBefore('-')?.toInt() ?: 0
        requests += name to start
        val out = client.getOutputStream()
        val content = files[name]
        val refused = status ?: if (content == null) 404 else if (start >= content.size) 416 else null
        if (refused != null || content == null) {
            out.write("HTTP/1.1 $refused No\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray())
            return
        }
        val first = if (start > 0) "206 Partial Content\r\nContent-Range: bytes $start-${content.size - 1}/${content.size}" else "200 OK"
        out.write("HTTP/1.1 $first\r\nContent-Length: ${content.size - start}\r\nConnection: close\r\n\r\n".toByteArray())
        var at = start
        val end = minOf(content.size.toLong(), start.toLong() + cutAfter).toInt()
        while (at < end) {
            val n = minOf(16_384, end - at)
            out.write(content, at, n)
            at += n
            if (bytesPerSecond != Int.MAX_VALUE) Thread.sleep(n * 1000L / bytesPerSecond)
        }
        out.flush()
    }

    override fun close() = socket.close()
}
