package dev.cortex.app

import android.app.ActivityManager
import android.content.Context
import android.os.Build
import java.io.File

/** What this phone has to work with. Read from the system, never guessed. */
data class DeviceFacts(
    val name: String,
    val chip: String,
    val androidApi: Int,
    val abis: List<String>,
    val totalRamMb: Long,
    val availableRamMb: Long,
    val isLowRamDevice: Boolean,
    val coreMaxMhz: List<Int>,
) {
    companion object {
        fun read(context: Context): DeviceFacts {
            val activityManager = context.getSystemService(ActivityManager::class.java)
            val memory = ActivityManager.MemoryInfo().also(activityManager::getMemoryInfo)
            return DeviceFacts(
                name = "${Build.MANUFACTURER} ${Build.MODEL}",
                chip = if (Build.VERSION.SDK_INT >= 31) "${Build.SOC_MANUFACTURER} ${Build.SOC_MODEL}" else Build.HARDWARE,
                androidApi = Build.VERSION.SDK_INT,
                abis = Build.SUPPORTED_ABIS.toList(),
                totalRamMb = memory.totalMem / MB,
                availableRamMb = memory.availMem / MB,
                isLowRamDevice = activityManager.isLowRamDevice,
                coreMaxMhz = (0 until Runtime.getRuntime().availableProcessors()).map(::maxMhz),
            )
        }

        private const val MB = 1024L * 1024L

        /** 0 when the phone hides this file, which some do. */
        private fun maxMhz(core: Int): Int = runCatching {
            File("/sys/devices/system/cpu/cpu$core/cpufreq/cpuinfo_max_freq").readText().trim().toInt() / 1000
        }.getOrDefault(0)
    }
}
