package dev.cortex.indexing

import android.app.ActivityManager
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Build
import android.os.PowerManager

enum class PauseReason { MEMORY, HEAT, BATTERY, STORAGE }

/** Says when background work has to wait. */
internal fun interface PhoneState {
    /** Null if work can go on. */
    fun pause(): PauseReason?
}

internal class RealPhoneState(private val context: Context) : PhoneState {
    override fun pause(): PauseReason? {
        val memory = ActivityManager.MemoryInfo()
        context.getSystemService(ActivityManager::class.java).getMemoryInfo(memory)
        val battery = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val scale = battery?.getIntExtra(BatteryManager.EXTRA_SCALE, 0) ?: 0
        val percent = if (scale > 0) battery!!.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) * 100 / scale else 100
        val charging = (battery?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0
        return when {
            memory.lowMemory -> PauseReason.MEMORY
            tooHot() -> PauseReason.HEAT
            percent <= LOW_BATTERY && !charging -> PauseReason.BATTERY
            context.dataDir.usableSpace < MIN_FREE_BYTES -> PauseReason.STORAGE
            else -> null
        }
    }

    // Android 9 does not report heat to apps.
    private fun tooHot() = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q &&
        context.getSystemService(PowerManager::class.java).currentThermalStatus >= PowerManager.THERMAL_STATUS_SEVERE

    private companion object {
        const val LOW_BATTERY = 15
        const val MIN_FREE_BYTES = 100L shl 20
    }
}
