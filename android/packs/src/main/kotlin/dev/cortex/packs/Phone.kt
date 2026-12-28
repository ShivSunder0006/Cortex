package dev.cortex.packs

import android.app.ActivityManager
import android.content.Context
import android.os.Build
import java.io.File

/** What decides which models a phone can use. @param ramMb what Android can use, a bit less than on the box */
data class Phone(val ramMb: Long, val lowRam: Boolean, val is64Bit: Boolean, val freeBytes: Long) {
    fun fit(pack: Pack): Fit = when {
        !is64Bit -> Fit.NOT_SUPPORTED
        freeBytes < pack.bytes + RESERVE_BYTES -> Fit.NO_SPACE
        lowRam || ramMb < pack.minRamMb -> Fit.LITTLE_MEMORY
        else -> Fit.GOOD
    }

    companion object {
        /** Left free for everything else on the phone. */
        const val RESERVE_BYTES = 100L shl 20

        fun of(context: Context, folder: File): Phone {
            val manager = context.getSystemService(ActivityManager::class.java)
            val memory = ActivityManager.MemoryInfo().also(manager::getMemoryInfo)
            return Phone(memory.totalMem shr 20, manager.isLowRamDevice, Build.SUPPORTED_64_BIT_ABIS.isNotEmpty(), folder.usableSpace)
        }
    }
}

enum class Fit {
    GOOD,

    /** It may work, but slowly, or Android may end it. The person decides. */
    LITTLE_MEMORY,
    NO_SPACE,
    NOT_SUPPORTED,
}
