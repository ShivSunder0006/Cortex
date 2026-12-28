package dev.cortex.indexing

import java.io.ByteArrayOutputStream
import java.util.Random

/** Builds a PDF with any number of pages. Page 7 has the word "unique7". */
internal object LongPdf {
    fun words(seed: Int, count: Int): String {
        val random = Random(seed.toLong())
        return List(count) { if (it % 12 == 11) "word${random.nextInt(400)}." else "word${random.nextInt(400)}" }.joinToString(" ")
    }

    fun build(pages: Int, seed: Int = 0): ByteArray {
        val objects = mutableListOf(
            "<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [${(0 until pages).joinToString(" ") { "${4 + 2 * it} 0 R" }}] /Count $pages >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        )
        for (page in 1..pages) {
            val lines = listOf("Page unique$page.") + words(seed * 1000 + page, 240).split(' ').chunked(10).map { it.joinToString(" ") }
            val content = lines.withIndex().joinToString("") { (i, line) -> "BT /F 10 Tf 40 ${760 - 14 * i} Td ($line) Tj ET\n" }
            objects += "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents ${3 + 2 * page} 0 R /Resources << /Font << /F 3 0 R >> >> >>"
            objects += "<< /Length ${content.length} >>\nstream\n$content\nendstream"
        }
        val out = ByteArrayOutputStream()
        fun put(text: String) = out.write(text.toByteArray())
        put("%PDF-1.7\n")
        val places = objects.mapIndexed { i, text -> out.size().also { put("${i + 1} 0 obj\n$text\nendobj\n") } }
        val table = out.size()
        put("xref\n0 ${objects.size + 1}\n0000000000 65535 f \n")
        places.forEach { put("%010d 00000 n \n".format(it)) }
        put("trailer\n<< /Size ${objects.size + 1} /Root 1 0 R >>\nstartxref\n$table\n%%EOF")
        return out.toByteArray()
    }
}
