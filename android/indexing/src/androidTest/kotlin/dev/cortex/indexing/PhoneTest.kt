package dev.cortex.indexing

import android.app.job.JobScheduler
import android.os.Build
import android.os.ParcelFileDescriptor
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

/** The parts that depend on Android itself: its signals and its scheduler. */
@RunWith(AndroidJUnit4::class)
class PhoneTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val phone = RealPhoneState(context)

    private fun shell(command: String): String =
        ParcelFileDescriptor.AutoCloseInputStream(instrumentation.uiAutomation.executeShellCommand(command)).use { it.reader().readText() }

    private suspend fun waitFor(expected: PauseReason?) {
        repeat(50) { if (phone.pause() != expected) delay(100) }
        assertEquals(expected, phone.pause())
    }

    @Test
    fun aLowBatteryPausesUnlessItCharges() = runBlocking {
        try {
            shell("dumpsys battery unplug")
            shell("dumpsys battery set level 15")
            waitFor(PauseReason.BATTERY)
            shell("dumpsys battery set ac 1")
            waitFor(null)
            shell("dumpsys battery unplug")
            shell("dumpsys battery set level 16")
            waitFor(null)
        } finally {
            shell("dumpsys battery reset")
        }
    }

    @Test
    fun aHotPhonePauses() = runBlocking {
        assumeTrue(Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q)
        try {
            shell("cmd thermalservice override-status 2")
            waitFor(null)
            shell("cmd thermalservice override-status 3")
            waitFor(PauseReason.HEAT)
        } finally {
            shell("cmd thermalservice reset")
        }
    }

    @Test
    fun androidGoesOnWithoutTheApp() = runBlocking {
        val indexing = Indexing.get(context)
        indexing.database.jobs.list().forEach { indexing.database.jobs.remove(it.id) }
        val text = "Slip number ${System.nanoTime()} for casting"
        indexing.importer.note(text)
        indexing.schedule()
        assertNotNull(context.getSystemService(JobScheduler::class.java).getPendingJob(1))
        shell("cmd jobscheduler run -f ${context.packageName} 1")
        withTimeout(20_000) { while (indexing.database.jobs.list().isNotEmpty()) delay(50) }
        assertEquals(text, indexing.database.search.find("casting slip").first { it.text == text }.text)
    }
}
