package dev.cortex.parser

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.os.IBinder
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.encryption.AccessPermission
import com.tom_roush.pdfbox.pdmodel.encryption.StandardProtectionPolicy
import dev.cortex.parser.Pdfs.CATALOG
import dev.cortex.parser.Pdfs.line
import dev.cortex.parser.Pdfs.onePage
import dev.cortex.parser.Pdfs.stream
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeoutOrNull
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.Random

/**
 * Every success here also shows that the process is locked down: the service refuses to run in one that is not.
 */
@RunWith(AndroidJUnit4::class)
class DocumentParserTest {
    private val context: Context = InstrumentationRegistry.getInstrumentation().targetContext
    private val folder = File(context.cacheDir, "parser-test")
    private val parser = DocumentParser(context)

    @Before
    fun create() {
        folder.mkdirs()
    }

    @After
    fun clear() {
        folder.deleteRecursively()
        assertEquals("No temporary files are left", emptyList<File>(), context.cacheDir.listFiles { f -> f.name.startsWith("parser") }!!.toList())
    }

    private fun parse(bytes: ByteArray, kind: FileKind = FileKind.PDF, pageMillis: Long = Limits.PAGE_MILLIS): ParseResult {
        val file = File(folder, "file").apply { writeBytes(bytes) }
        val start = SystemClock.elapsedRealtime()
        return runBlocking { parser.parse(file, kind, pageMillis) }.also {
            Log.i("CortexParserTest", "${bytes.size} bytes in ${SystemClock.elapsedRealtime() - start} ms: ${it.toString().replace('\n', ' ').take(200)}")
        }
    }

    private fun pages(result: ParseResult) = (result as ParseResult.Success).pages

    private fun failure(reason: ParseFailure) = ParseResult.Failure(reason)

    @Test
    fun pagesKeepTheirNumbersAndStates() {
        val pages = pages(parse(Pdfs.sixPages()))
        assertEquals(
            listOf(PageState.TEXT, PageState.SCAN, PageState.EMPTY, PageState.UNREADABLE, PageState.DAMAGED, PageState.TEXT),
            pages.map(ParsedPage::state),
        )
        assertEquals("First line of the first page,\nwhich goes on here.\n\nA new paragraph.\n\n", pages[0].text)
        assertEquals("Last page about glaze.", pages[5].text)
    }

    @Test
    fun readingGoesOnAtAnyPage() = runBlocking {
        val file = File(folder, "file").apply { writeBytes(Pdfs.sixPages()) }
        val all = mutableListOf<ParsedPage>()
        assertNull(parser.read(file, FileKind.PDF, 0, onPage = all::add))
        for (skip in listOf(1, 4, 6, 9)) {
            val rest = mutableListOf<ParsedPage>()
            assertNull(parser.read(file, FileKind.PDF, skip, onPage = rest::add))
            assertEquals(all.drop(skip), rest)
        }
    }

    @Test
    fun textFiles() {
        assertEquals(listOf(ParsedPage("# Grüße\n\nText", PageState.TEXT)), pages(parse("# Grüße\r\n\r\nText\n".toByteArray(), FileKind.TEXT)))
        assertEquals(failure(ParseFailure.NOT_TEXT), parse(ByteArray(5000) { (it * 37).toByte() }, FileKind.TEXT))
        assertEquals(failure(ParseFailure.NOT_TEXT), parse(ByteArray(0), FileKind.TEXT))
    }

    private fun locked(password: String): ByteArray {
        PDFBoxResourceLoader.init(context)
        val out = java.io.ByteArrayOutputStream()
        PDDocument.load(onePage(stream(line("Secret glaze.")))).use {
            it.protect(StandardProtectionPolicy("owner", password, AccessPermission()).apply { encryptionKeyLength = 128 })
            it.save(out)
        }
        return out.toByteArray()
    }

    @Test
    fun passwords() {
        assertEquals(failure(ParseFailure.LOCKED), parse(locked("secret")))
        // Many PDFs only forbid printing or copying. They open without a password.
        assertEquals("Secret glaze.", pages(parse(locked(""))).single().text)
        val certificate = String(locked(""), Charsets.ISO_8859_1).replace("/Filter /Standard", "/Filter /Adobe.PubSec")
        assertEquals(failure(ParseFailure.LOCKED), parse(certificate.toByteArray(Charsets.ISO_8859_1)))
    }

    /** Files that try to use up memory, stack or time. What counts: a clear end, and the app goes on. */
    @Test
    fun hostileFiles() {
        val good = onePage(stream(line("Fine.")))
        val page = "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] >>"
        val spaces = Pdfs.bomb(300)
        val files = mapOf(
            "random bytes" to ByteArray(20_000).also(Random(1)::nextBytes),
            "only the first line" to "%PDF-1.7\n".toByteArray(),
            "no pages" to Pdfs.build(CATALOG, "<< /Type /Pages /Kids [] /Count 0 >>"),
            "pages that contain themselves" to Pdfs.build(CATALOG, "<< /Type /Pages /Kids [2 0 R 3 0 R] /Count 2 >>", "<< /Type /Pages /Parent 2 0 R /Kids [2 0 R] /Count 1 >>"),
            "two billion pages" to Pdfs.build(CATALOG, "<< /Type /Pages /Kids [3 0 R] /Count 2147483647 >>", page),
            "deep lists" to Pdfs.build(CATALOG, "<< /Type /Pages /Kids [3 0 R] /Count 1 >>", page, "[".repeat(400_000)),
            "deep lists in the catalog" to Pdfs.build("<< /Type /Catalog /Pages 2 0 R /X " + "[".repeat(400_000) + " >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>", page),
            "300 MB of spaces in ${spaces.size} bytes" to onePage(stream(spaces, "/Filter /FlateDecode")),
            "a form that draws itself" to onePage(
                stream("/X Do"), "/XObject << /X 6 0 R >>",
                stream("/X Do /X Do".toByteArray(), "/Type /XObject /Subtype /Form /BBox [0 0 9 9] /Resources << /XObject << /X 6 0 R >> >>"),
            ),
            "a length far beyond the end" to onePage("<< /Length 2000000000 >>\nstream\n${line("x")}\nendstream"),
            "an older table that is itself" to String(good, Charsets.ISO_8859_1).let { it.replace("/Root 1 0 R", "/Root 1 0 R /Prev ${it.indexOf("xref\n")}") }.toByteArray(Charsets.ISO_8859_1),
        )
        for ((name, bytes) in files) {
            Log.i("CortexParserTest", name)
            val result = parse(bytes, pageMillis = 5_000)
            if (result is ParseResult.Success) assertTrue(name, result.pages.size <= 2)
            assertEquals("After: $name", "Fine.", pages(parse(good)).single().text)
        }
    }

    /** Cuts and changes a good file at random places. */
    @Test
    fun damagedFiles() {
        val good = Pdfs.sixPages()
        val random = Random(2)
        val results = List(40) { round ->
            val bytes = good.copyOf(if (round % 4 == 0) random.nextInt(good.size) else good.size)
            if (round % 4 != 0 && bytes.isNotEmpty()) repeat(1 shl random.nextInt(8)) { bytes[random.nextInt(bytes.size)] = random.nextInt(256).toByte() }
            parse(bytes, pageMillis = 5_000)
        }
        val ends = results.groupingBy { if (it is ParseResult.Failure) it.reason.name else "read" }.eachCount()
        Log.i("CortexParserTest", "Damaged files: $ends")
        assertNull("The process never died without a reason", ends["CRASHED"])
        assertNull(ends["TIMEOUT"])
    }

    @Test
    fun aSlowDocumentIsStopped() {
        assertEquals(failure(ParseFailure.TIMEOUT), parse(Pdfs.sixPages(), pageMillis = 0))
        assertEquals(6, pages(parse(Pdfs.sixPages())).size)
    }

    private fun longDocument(): File {
        val content = stream((1..4_000).joinToString("") { line("Line $it", it % 700) })
        val kids = List(400) { "${it + 5} 0 R" }
        val pages = kids.map { "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents 4 0 R /Resources << /Font << /F 3 0 R >> >> >>" }
        val all = Pdfs.build(CATALOG, "<< /Type /Pages /Kids [${kids.joinToString(" ")}] /Count ${kids.size} >>", Pdfs.FONT, content, *pages.toTypedArray())
        return File(folder, "long").apply { writeBytes(all) }
    }

    @Test
    fun theAppSurvivesTheEndOfTheParser() = runBlocking {
        val file = longDocument()
        val running = async { parser.parse(file, FileKind.PDF) }
        delay(2_000)
        assertTrue("Still reading", running.isActive)
        val connection = object : ServiceConnection {
            override fun onServiceConnected(name: ComponentName, service: IBinder) = IParser.Stub.asInterface(service).exit()
            override fun onServiceDisconnected(name: ComponentName) = Unit
        }
        context.bindService(Intent(context, ParserService::class.java), connection, Context.BIND_AUTO_CREATE)
        assertEquals(failure(ParseFailure.CRASHED), running.await())
        context.unbindService(connection)
        assertEquals(6, pages(parse(Pdfs.sixPages())).size)
    }

    @Test
    fun cancellingEndsTheParser() {
        val file = longDocument()
        val start = SystemClock.elapsedRealtime()
        assertNull(runBlocking { withTimeoutOrNull(1_500) { parser.parse(file, FileKind.PDF) } })
        assertTrue(SystemClock.elapsedRealtime() - start < 8_000)
        assertEquals(6, pages(parse(Pdfs.sixPages())).size)
    }

    /** A large scan must not need as much memory as it has bytes. */
    @Test
    fun aLargeScan() {
        val file = File(folder, "scan")
        val objects = Pdfs.onePageObjects(
            stream("q 600 0 0 800 0 0 cm /I Do Q"), "/XObject << /I 6 0 R >>", Pdfs.Noise(250_000_000),
        )
        file.outputStream().buffered().use { Pdfs.write(it, *objects) }
        val result = runBlocking { parser.parse(file, FileKind.PDF) }
        assertEquals(listOf(ParsedPage("", PageState.SCAN)), pages(result))
    }

    @Test
    fun overflowKeepsManyBuffersApart() {
        val file = File(folder, "overflow").apply { createNewFile() }
        ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_WRITE).use { descriptor ->
            Overflow(descriptor.fileDescriptor).use { overflow ->
                val random = Random(4)
                val expected = MutableList(60) { ByteArray(0) }
                val buffers = MutableList(60) { overflow.createBuffer() }
                repeat(6_000) {
                    val i = random.nextInt(60)
                    if (random.nextInt(100) == 0) {
                        buffers[i].close()
                        buffers[i] = overflow.createBuffer()
                        expected[i] = ByteArray(0)
                    }
                    val part = ByteArray(random.nextInt(9_000)).also(random::nextBytes)
                    buffers[i].seek(buffers[i].length())
                    buffers[i].write(part)
                    expected[i] += part
                }
                assertTrue("It must not fit into the cache", expected.sumOf { it.size } > 16_000_000)
                for ((content, buffer) in expected.zip(buffers)) {
                    buffer.seek(0)
                    assertArrayEquals(content, buffer.readFully(content.size))
                    assertEquals(-1, buffer.read())
                }
            }
        }
    }
}
