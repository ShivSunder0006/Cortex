package dev.cortex.app

import android.app.Application
import dev.cortex.indexing.Indexing
import dev.cortex.indexing.ReaderCheck
import dev.cortex.packs.CatalogReader
import dev.cortex.packs.CoreCheck
import dev.cortex.packs.PackCheck
import dev.cortex.packs.PackHost
import dev.cortex.packs.PackManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import java.io.File

class CortexApplication : Application(), PackHost {
    /** Not in the backup of the phone: whoever has the app can load the models again. */
    val packFolder by lazy { File(noBackupFilesDir, "packs") }

    /** Opens the database the first time, so not on the main thread. */
    override val packs by lazy {
        PackManager(
            this,
            Indexing.get(this).database.packs,
            BuildConfig.PACK_KEY.ifEmpty { null }?.let(::CatalogReader),
            BuildConfig.PACK_URL.ifEmpty { null },
            { pack, files -> checkOf(pack.id).run(pack, files) },
            packFolder,
            appVersion = BuildConfig.VERSION_CODE,
            // Documents that are already here now get their vectors, or the text of their pictures.
            onActive = { id -> Indexing.get(this).run { if (id == "reader") readPicturesAgain() else start() } },
        )
    }
    val models by lazy { Models(this) }

    private fun checkOf(id: String): PackCheck = when (id) {
        "core" -> CoreCheck(this)
        "reader" -> ReaderCheck(this)
        else -> error("This version of the app has no use for $id")
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    @Volatile
    private var opened = false

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (level >= TRIM_MEMORY_BACKGROUND && opened) scope.launch { Indexing.get(this@CortexApplication).models.close() }
    }

    /** Call it once the library is open. Before that there is no memory to give back. */
    fun libraryIsOpen() {
        opened = true
    }
}
