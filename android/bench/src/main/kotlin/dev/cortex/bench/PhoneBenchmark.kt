package dev.cortex.bench

import android.app.UiAutomation
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Runs the measurements listed in plan.json, each in a fresh app process, and saves one JSON file
 * per measurement. This is what `scripts/bench_device.py` does through adb, for phones without a cable.
 * `scripts/bench_firebase.py` writes the plan and collects the results.
 */
@RunWith(AndroidJUnit4::class)
class PhoneBenchmark {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()

    // Without this flag, connecting would switch off accessibility services on the phone.
    private val shell = instrumentation.getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES)

    @Suppress("DEPRECATION") // Test Lab can collect files from the media folder, but not from Android/data.
    private val results = File(instrumentation.targetContext.externalMediaDirs.first(), "results")

    /** Commands run without a shell: no quotes, pipes or wildcards. */
    private fun run(command: String): String =
        ParcelFileDescriptor.AutoCloseInputStream(shell.executeShellCommand(command)).use {
            it.readBytes().decodeToString()
        }

    @Test
    fun runPlan() {
        results.deleteRecursively()
        assertTrue("Cannot create $results", results.mkdirs())
        File(results, "getprop.txt").writeText(run("getprop"))
        File(results, "meminfo.txt").writeText(run("cat /proc/meminfo"))
        File(results, "cpuinfo.txt").writeText(run("cat /proc/cpuinfo"))

        val plan = JSONObject(run("cat $FOLDER/plan.json"))
        val deadline = SystemClock.elapsedRealtime() + plan.getLong("budget_s") * 1000
        val cases = plan.getJSONArray("cases")
        val skipped = JSONArray()
        var measured = 0
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i)
            val id = case.getString("id")
            val left = deadline - SystemClock.elapsedRealtime()
            if (left < MIN_CASE_MS) {
                skipped.put(id)
                continue
            }
            val result = measure(case.getJSONObject("extras"), minOf(left, plan.getLong("case_timeout_s") * 1000))
            if (!result.has("failure")) measured++
            File(results, "$id.json").writeText(result.toString())
            Log.i("CortexBench", "$id $result")
        }
        File(results, "skipped.json").writeText(skipped.toString())
        assertTrue("No measurement worked", measured > 0)
    }

    private fun measure(extras: JSONObject, timeoutMs: Long): JSONObject {
        val name = "bench-${SystemClock.elapsedRealtime()}.json"
        val out = "/sdcard/Android/data/$APP/files/harness/$name"
        val args = extras.keys().asSequence().joinToString(" ") { key ->
            when (val value = extras.get(key)) {
                is Boolean -> "--ez $key $value"
                is Int -> "--ei $key $value"
                else -> "--es $key $value"
            }
        }
        run("am force-stop $APP")
        run("input keyevent KEYCODE_WAKEUP")
        val started = run("am start -W -n $APP/.HarnessActivity --es out $name $args")
        if ("Status: ok" !in started) return failure("The harness did not start: $started")

        val end = SystemClock.elapsedRealtime() + timeoutMs
        while (SystemClock.elapsedRealtime() < end) {
            // Check the process first. Otherwise a run that finishes between the two checks looks like a crash.
            val alive = run("pidof $APP").isNotBlank()
            val text = run("cat $out")
            if (text.isNotBlank()) {
                val result = JSONObject(text)
                return if (result.has("error")) failure(result.getString("error")) else result
            }
            if (!alive) return failure(DIED)
            SystemClock.sleep(1000)
        }
        run("am force-stop $APP")
        return failure("No result after ${timeoutMs / 1000} s")
    }

    private fun failure(reason: String) = JSONObject().put("failure", reason)

    private companion object {
        const val APP = "dev.cortex.app"
        const val FOLDER = "/data/local/tmp/cortex"
        const val MIN_CASE_MS = 60_000L

        // Android kills the process without a message when memory runs out.
        const val DIED = "The app process died, most likely because the phone ran out of memory"
    }
}
