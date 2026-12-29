package dev.cortex.parser

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.cortex.parser.Pdfs.line
import dev.cortex.parser.Pdfs.stream
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File

/** Reads scanned pages in the parser process. Needs the files of the reader pack in /data/local/tmp/cortex/reader/m. */
@RunWith(AndroidJUnit4::class)
class PictureTest {
    private val context: Context = InstrumentationRegistry.getInstrumentation().targetContext
    private val folder = File(context.cacheDir, "picture-test")
    private val names = listOf("det.ncnn.param", "det.ncnn.bin", "en.ncnn.param", "en.ncnn.bin", "en.txt", "hi.ncnn.param", "hi.ncnn.bin", "hi.txt")
    private lateinit var models: Map<String, File>

    @Before
    fun copyModels() {
        val source = File("/data/local/tmp/cortex/reader/m")
        assumeTrue("No models on this phone", names.all { File(source, it).canRead() })
        folder.mkdirs()
        // Android does not let the parser process read files from there, only those of the app.
        models = PictureReader.ROLES.zip(names).associate { (role, name) -> role to File(source, name).copyTo(File(folder, name), overwrite = true) }
    }

    @After
    fun clear() {
        folder.deleteRecursively()
    }

    private val sentences = listOf("The kiln must cool down slowly", "before anybody opens the door.", "Glaze number 47 needs 1240 degrees.", "Write the time into the book.")

    private fun scan(quarters: Int): ByteArray {
        val bitmap = Bitmap.createBitmap(1240, 1754, Bitmap.Config.ARGB_8888)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = 44f }
        Canvas(bitmap).apply {
            drawColor(Color.WHITE)
            sentences.forEachIndexed { i, text -> drawText(text, 150f, 300f + 90 * i, paint) }
        }
        val turned = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, android.graphics.Matrix().apply { setRotate(90f * quarters) }, true)
        val jpeg = ByteArrayOutputStream().also { turned.compress(Bitmap.CompressFormat.JPEG, 85, it) }.toByteArray()
        return stream(jpeg, "/Type /XObject /Subtype /Image /Width ${turned.width} /Height ${turned.height} /BitsPerComponent 8 /ColorSpace /DeviceRGB /Filter /DCTDecode")
    }

    /** 1: scan, 2: text, 3: scan upside down, 4: scan on its side */
    private fun document(): File {
        val picture = "q 600 0 0 800 0 0 cm /I Do Q"
        val contents = listOf(picture to 0, line("This page has real text on it.") to 0, picture to 2, picture to 1)
        val kids = List(4) { "${4 + 3 * it} 0 R" }.joinToString(" ")
        val objects = contents.flatMapIndexed { i, (content, quarters) ->
            listOf<Any>(
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents ${5 + 3 * i} 0 R /Resources << /Font << /F 3 0 R >> /XObject << /I ${6 + 3 * i} 0 R >> >> >>",
                stream(content),
                scan(quarters),
            )
        }
        return File(folder, "scan.pdf").apply { writeBytes(Pdfs.build(Pdfs.CATALOG, "<< /Type /Pages /Kids [$kids] /Count 4 >>", Pdfs.FONT, *objects.toTypedArray())) }
    }

    private fun states(models: Map<String, File>?, readFrom: Int = 0): List<PageState> = runBlocking {
        buildList { assertNull(DocumentParser(context) { models }.read(document(), FileKind.PDF, 0, readFrom) { add(it.state) }) }
    }

    @Test
    fun scannedPagesAreRead() = runBlocking {
        val parser = DocumentParser(context) { models }
        assertTrue(parser.readsPictures)
        val start = SystemClock.elapsedRealtime()
        val pages = (parser.parse(document(), FileKind.PDF) as ParseResult.Success).pages
        Log.i("CortexParserTest", "Four pages in ${SystemClock.elapsedRealtime() - start} ms: $pages")
        assertEquals(listOf(PageState.RECOGNIZED, PageState.TEXT, PageState.RECOGNIZED, PageState.RECOGNIZED), pages.map { it.state })
        assertEquals("This page has real text on it.", pages[1].text.trim())
        for (i in listOf(0, 2, 3)) assertEquals("Page ${i + 1}", sentences.joinToString(" "), pages[i].text.trim().replace(Regex("\\s+"), " "))
    }

    @Test
    fun withoutModelsAPictureStaysAPicture() {
        val pictures = listOf(PageState.SCAN, PageState.TEXT, PageState.SCAN, PageState.SCAN)
        assertEquals(pictures, states(null))
        assertEquals("Files are missing", pictures, states(models - "hi"))
        assertEquals("Not asked for", pictures, states(models, Int.MAX_VALUE))
        assertEquals("Not the first one", listOf(PageState.SCAN, PageState.TEXT, PageState.RECOGNIZED, PageState.RECOGNIZED), states(models, 1))
        val junk = File(folder, "junk").apply { writeText("no model") }
        assertEquals("Not a model", pictures, states(models + ("lines" to junk)))
    }

    /** In the process of the test, because the time is set inside. */
    @Test
    fun aSlowPageIsGivenUp() {
        val opened = PictureReader.ROLES.map { ParcelFileDescriptor.open(models.getValue(it), ParcelFileDescriptor.MODE_READ_ONLY) }.toTypedArray()
        ParcelFileDescriptor.open(document(), ParcelFileDescriptor.MODE_READ_ONLY).use { pdf ->
            PictureReader(pdf.fileDescriptor, opened).use { reader ->
                assertNull(reader.read(0, 1))
                assertTrue("The next page gets its own time", reader.read(0, 30_000)!!.contains("kiln"))
                assertNull("There is no such page", reader.read(4, 30_000))
            }
        }
    }
}
