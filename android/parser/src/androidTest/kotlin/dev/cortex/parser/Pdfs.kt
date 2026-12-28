package dev.cortex.parser

import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.OutputStream
import java.util.Random
import java.util.zip.Deflater
import java.util.zip.DeflaterOutputStream

/** Builds small PDFs by hand, so that they can be wrong in exactly one place. */
internal object Pdfs {
    /** The first object must be the catalog. Object numbers start at 1. */
    fun build(vararg objects: Any): ByteArray = ByteArrayOutputStream().also { write(it, *objects) }.toByteArray()

    /** A picture that is too large to build in memory. */
    class Noise(val size: Int)

    fun write(target: OutputStream, vararg objects: Any) {
        val out = DataOutputStream(target) // Counts what it writes.
        fun put(text: String) = out.write(text.toByteArray(Charsets.ISO_8859_1))
        put("%PDF-1.7\n")
        val places = objects.mapIndexed { i, content ->
            out.size().also {
                put("${i + 1} 0 obj\n")
                when (content) {
                    is ByteArray -> out.write(content)
                    is Noise -> {
                        put("<< /Length ${content.size} $PICTURE >>\nstream\n")
                        val block = ByteArray(100_000).also(Random(3)::nextBytes)
                        repeat(content.size / block.size) { out.write(block) }
                        put("\nendstream")
                    }
                    else -> put(content as String)
                }
                put("\nendobj\n")
            }
        }
        val start = out.size()
        put("xref\n0 ${objects.size + 1}\n0000000000 65535 f \n")
        places.forEach { put("%010d 00000 n \n".format(it)) }
        put("trailer\n<< /Size ${objects.size + 1} /Root 1 0 R >>\nstartxref\n$start\n%%EOF")
    }

    fun stream(content: ByteArray, extra: String = ""): ByteArray =
        "<< /Length ${content.size} $extra >>\nstream\n".toByteArray() + content + "\nendstream".toByteArray()

    fun stream(content: String) = stream(content.toByteArray(Charsets.ISO_8859_1))

    /** Many megabytes of spaces, compressed to about a thousandth. */
    fun bomb(megabytes: Int): ByteArray = ByteArrayOutputStream().also { out ->
        DeflaterOutputStream(out, Deflater(9)).use { compressed ->
            val block = ByteArray(1_000_000) { ' '.code.toByte() }
            repeat(megabytes) { compressed.write(block) }
        }
    }.toByteArray()

    const val CATALOG = "<< /Type /Catalog /Pages 2 0 R >>"
    const val FONT = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    /** One page with one content stream, as object 5. Object 4 is the font, further objects start at 6. */
    fun onePage(content: Any, resources: String = "", vararg more: Any) =
        build(*onePageObjects(content, resources, *more))

    fun onePageObjects(content: Any, resources: String = "", vararg more: Any) = arrayOf(
        CATALOG,
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents 5 0 R /Resources << /Font << /F 4 0 R >> $resources >> >>",
        FONT,
        content,
        *more,
    )

    fun line(text: String, y: Int = 700) = "BT /F 12 Tf 50 $y Td ($text) Tj ET\n"

    const val PICTURE = "/Type /XObject /Subtype /Image /Width 8 /Height 8 /BitsPerComponent 8 /ColorSpace /DeviceGray"

    /** 1: text, 2: scan with a page number, 3: empty, 4: old Hindi font, 5: broken, 6: text */
    fun sixPages(): ByteArray {
        val contents = listOf(
            line("First line of the first page,") + line("which goes on here.", 686) + line("A new paragraph.", 600),
            "q 600 0 0 800 0 0 cm /I Do Q " + line("2"),
            "",
            "BT /H 12 Tf 50 700 Td (fgUnh Hkk\"kk esa fy[kk gqvk) Tj ET",
            "",
            line("Last page about glaze."),
        )
        val kids = List(6) { "${7 + 2 * it} 0 R" }.joinToString(" ")
        val resources = "<< /Font << /F 3 0 R /H 4 0 R >> /XObject << /I 5 0 R >> >>"
        val pages = contents.flatMapIndexed { i, content ->
            listOf<Any>(
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents ${8 + 2 * i} 0 R /Resources $resources >>",
                // Page 5 says that it is compressed, but it is not.
                if (i == 4) stream("this is not compressed".toByteArray(), "/Filter /FlateDecode") else stream(content),
            )
        }
        return build(
            CATALOG,
            "<< /Type /Pages /Kids [$kids] /Count 6 >>",
            FONT,
            "<< /Type /Font /Subtype /TrueType /BaseFont /ABCDEF+KrutiDev010 /Encoding /WinAnsiEncoding >>",
            stream(ByteArray(64), PICTURE),
            "<< >>",
            *pages.toTypedArray(),
        )
    }
}
