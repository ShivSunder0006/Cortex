package dev.cortex.bench

import android.app.UiAutomation
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Experiment J on a phone without a cable: reads the test pages with the program `read_pages`, three times in a row.
 * `scripts/read_firebase.py` sends the program, its models and the pages as one archive, and collects the results.
 */
@RunWith(AndroidJUnit4::class)
class PageReading {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val shell = instrumentation.getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES)

    @Suppress("DEPRECATION") // Test Lab can collect files from the media folder, but not from Android/data.
    private val results = File(instrumentation.targetContext.externalMediaDirs.first(), "results")

    /** Commands run without a shell: no quotes, pipes or wildcards. */
    private fun run(command: String): ByteArray =
        ParcelFileDescriptor.AutoCloseInputStream(shell.executeShellCommand(command)).use { it.readBytes() }

    private fun save(name: String, command: String) = File(results, name).writeBytes(run(command))

    @Test
    fun readPages() {
        assumeTrue("No pages were sent", run("ls $FOLDER/reader.tar.gz").isNotEmpty())
        results.deleteRecursively()
        assertTrue("Cannot create $results", results.mkdirs())
        save("getprop.txt", "getprop")
        save("meminfo.txt", "cat /proc/meminfo")
        save("cpuinfo.txt", "cat /proc/cpuinfo")
        run("tar xzf $FOLDER/reader.tar.gz -C $FOLDER")
        run("chmod 755 $FOLDER/read_pages")
        val pages = run("ls $FOLDER/pages").decodeToString().lines().filter { it.endsWith(".ppm") }
        assertTrue("The archive holds no pages", pages.isNotEmpty())

        val end = SystemClock.elapsedRealtime() + BUDGET_MS
        for (pass in 1..PASSES) {
            val left = (end - SystemClock.elapsedRealtime()) / 1000
            if (left < 60) break
            save("battery$pass.txt", "dumpsys battery")
            save("pass$pass.txt", "timeout $left $FOLDER/read_pages $FOLDER/m ${pages.joinToString(" ") { "$FOLDER/pages/$it" }}")
            // The text is the same in every pass, so it is safe after the first one.
            if (pass == 1) for (page in pages) save("$page.txt", "cat $FOLDER/pages/$page.txt")
        }
        save("battery_end.txt", "dumpsys battery")
        assertTrue("The program did not finish", "VmHWM" in File(results, "pass1.txt").readText())
    }

    private companion object {
        const val FOLDER = "/data/local/tmp/cortex"
        const val PASSES = 3
        const val BUDGET_MS = 35 * 60_000L
    }
}
