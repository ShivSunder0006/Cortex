package dev.cortex.parser

import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Reads the PDFs in /data/local/tmp/cortex/pdf and saves the pages as JSON in the files folder of the test app. That
 * way they can be compared with another reader, see `scripts/compare_pdf.py`. Skipped if there are none.
 */
@RunWith(AndroidJUnit4::class)
class RealPdfTest {
    @Test
    fun readAll() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val pdfs = File("/data/local/tmp/cortex/pdf").listFiles { file -> file.extension == "pdf" }.orEmpty().sorted()
        assumeTrue("No PDFs to read", pdfs.isNotEmpty())
        for (pdf in pdfs) {
            val copy = pdf.copyTo(File(context.cacheDir, pdf.name), overwrite = true)
            val start = SystemClock.elapsedRealtime()
            val result = runBlocking { DocumentParser(context).parse(copy, FileKind.PDF) }
            val ms = SystemClock.elapsedRealtime() - start
            copy.delete()
            Log.i("CortexParserTest", "${pdf.name}: ${pdf.length() / 1000} kB in $ms ms")
            assertTrue("${pdf.name}: $result", result is ParseResult.Success)
            val pages = JSONArray((result as ParseResult.Success).pages.map { JSONArray(listOf(it.state.name, it.text)) })
            File(context.filesDir, "${pdf.name}.json").writeText(pages.toString())
        }
    }
}
