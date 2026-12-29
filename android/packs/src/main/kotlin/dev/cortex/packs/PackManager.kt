package dev.cortex.packs

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.util.Log
import dev.cortex.data.PackRow
import dev.cortex.data.PackState
import dev.cortex.data.PackTable
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.util.zip.ZipInputStream

/** What the pack manager does right now. */
sealed interface PackWork {
    data object Idle : PackWork
    data object Importing : PackWork
    data class Downloading(val id: String, val done: Long, val total: Long) : PackWork
    data class Checking(val id: String) : PackWork
    data class Waiting(val id: String, val reason: WaitReason) : PackWork
}

enum class WaitReason { NETWORK, WIFI }

/** @param files by their role in the pack, see `configs/packs.json` */
data class InstalledPack(val pack: Pack, val files: Map<String, File>, val speedMillis: Long)

enum class NetworkState { NONE, COSTS_MONEY, FREE }

/** Loads the models of a pack and uses them once. Throws if they do not work. */
fun interface PackCheck {
    /** @return how long one use takes, in milliseconds: a question for Core, a page for the reader */
    suspend fun run(pack: Pack, files: Map<String, File>): Long
}

/**
 * Brings model packs onto the phone. A pack becomes active only when all its files are right and its models have worked once.
 * Until then the version before stays in use. Everything it has to remember is in the database, so it can be stopped at any time.
 *
 * @param reader null if this build has no key, then nothing can be installed
 * @param baseUrl folder with `catalog.txt` and the files. Null if this build cannot download
 */
class PackManager(
    private val context: Context,
    private val table: PackTable,
    private val reader: CatalogReader?,
    private val baseUrl: String?,
    private val check: PackCheck,
    folder: File,
    private val network: () -> NetworkState = { networkState(context) },
    private val appVersion: Int = Int.MAX_VALUE,
    private val reserveBytes: Long = Phone.RESERVE_BYTES,
    private val onActive: (id: String) -> Unit = {},
) {
    private val files = PackFiles(folder)
    private val downloader = baseUrl?.let(::Downloader)
    private val oneAtATime = Mutex()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var running: Job? = null
    private val wake = Channel<Unit>(Channel.CONFLATED)
    private val mutableWork = MutableStateFlow<PackWork>(PackWork.Idle)
    val work: StateFlow<PackWork> = mutableWork
    val canInstall get() = reader != null
    val canDownload get() = reader != null && downloader != null

    init {
        table.checksInterrupted(PackFailure.CHECK_CRASHED.name)
        for (row in table.list()) {
            val lost = row.state == PackState.ACTIVE && !row.pack().files.all(files::has)
            if (lost) table.failed(row.id, row.version, PackFailure.FILE_LOST.name)
        }
        tidy()
    }

    private fun PackRow.pack() = Pack.of(manifest)

    /** The known list. Checked again, so that a list with an old key ends with that key. */
    fun catalog(): Catalog? = table.signedList()?.let { text ->
        try {
            reader?.read(text.toByteArray())
        } catch (e: PackException) {
            null
        }
    }

    fun rows(): List<PackRow> = table.list()

    fun active(id: String): InstalledPack? = table.list().firstOrNull { it.id == id && it.state == PackState.ACTIVE }?.let { row ->
        val pack = row.pack()
        InstalledPack(pack, pack.files.associate { it.role to files.file(it) }, row.speedMillis ?: 0)
    }

    /** Gets the newest list. */
    suspend fun refresh(): Catalog {
        val source = downloader ?: throw PackException(PackFailure.NO_NETWORK)
        return try {
            withContext(Dispatchers.IO) { accept(source.small(LIST, CatalogReader.MAX_BYTES)) }
        } catch (e: IOException) {
            throw PackException(PackFailure.NO_NETWORK, e)
        }
    }

    private fun accept(signed: ByteArray): Catalog {
        val catalog = (reader ?: throw PackException(PackFailure.NOT_SIGNED)).read(signed)
        if (!table.saveSignedList(catalog.sequence, String(signed))) throw PackException(PackFailure.OLD_LIST)
        return catalog
    }

    /** Asks for a pack from the list. The work goes on by itself. */
    suspend fun install(pack: Pack, anyNetwork: Boolean) {
        if (pack.minAppVersion > appVersion) throw PackException(PackFailure.OLD_APP)
        stopWork {
            table.want(pack.id, pack.version, pack.manifest, anyNetwork)
            tidy()
        }
    }

    /** Stops an installation and deletes what it has loaded. The active version stays. */
    suspend fun cancel(id: String) = stopWork {
        table.cancel(id)
        tidy()
    }

    suspend fun remove(id: String) = stopWork {
        table.remove(id)
        tidy()
    }

    private suspend fun stopWork(change: () -> Unit) {
        synchronized(this) { running }?.let {
            it.cancel()
            it.join()
        }
        oneAtATime.withLock { withContext(Dispatchers.IO) { change() } }
        start()
    }

    /** Files that no wanted or installed pack needs are deleted. */
    private fun tidy() = files.keepOnly(table.list().filter { it.state != PackState.FAILED }.map { it.pack() })

    /** Works on what is wanted, now and, through a job, also after the app was closed. */
    @Synchronized
    fun start() {
        if (running?.isActive == true) {
            wake.trySend(Unit)
            return
        }
        val waiting = waiting()
        if (waiting.isEmpty()) return
        schedule(waiting)
        running = scope.launch {
            while (!run()) withTimeoutOrNull(WAIT_MILLIS) { wake.receive() }
        }.also { job ->
            // Something may have been added just after the last look.
            job.invokeOnCompletion { if (it == null && waiting().isNotEmpty()) start() }
        }
    }

    private fun waiting() = table.list().filter { it.state == PackState.WANTED }

    private fun schedule(waiting: List<PackRow>) {
        val bytes = waiting.sumOf { files.missing(it.pack()) }
        if (downloader == null || bytes == 0L) return
        val type = if (waiting.any { it.anyNetwork }) JobInfo.NETWORK_TYPE_ANY else JobInfo.NETWORK_TYPE_UNMETERED
        val job = JobInfo.Builder(JOB_ID, ComponentName(context, PackJobService::class.java))
            .setRequiredNetworkType(type)
            .setRequiresStorageNotLow(true)
            .setEstimatedNetworkBytes(bytes, 0)
            .build()
        context.getSystemService(JobScheduler::class.java).schedule(job)
    }

    /** @return true if nothing is waiting anymore */
    suspend fun run(): Boolean = oneAtATime.withLock {
        withContext(Dispatchers.IO) {
            try {
                while (true) {
                    val row = waiting().firstOrNull() ?: break
                    val pack = row.pack()
                    val wait = try {
                        load(pack, row.anyNetwork) ?: activate(pack).let { null }
                    } catch (e: PackException) {
                        fail(pack, e.reason)
                        null
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        Log.w(TAG, "Installing ${pack.id} ${pack.version} failed", e)
                        fail(pack, if (files.freeBytes < reserveBytes / 2) PackFailure.NO_SPACE else PackFailure.UNKNOWN)
                        null
                    }
                    if (wait != null) {
                        mutableWork.value = PackWork.Waiting(pack.id, wait)
                        return@withContext false
                    }
                }
                mutableWork.value = PackWork.Idle
                true
            } catch (e: CancellationException) {
                mutableWork.value = PackWork.Idle
                throw e
            }
        }
    }

    private fun fail(pack: Pack, reason: PackFailure) {
        table.failed(pack.id, pack.version, reason.name)
        tidy()
    }

    /** @return why it cannot go on now, or null if all files are here */
    private suspend fun load(pack: Pack, anyNetwork: Boolean): WaitReason? {
        val needed = files.missing(pack)
        if (needed > 0 && files.freeBytes < needed + reserveBytes) throw PackException(PackFailure.NO_SPACE)
        val source = downloader
        for (file in pack.files.distinctBy { it.sha256 }.filterNot(files::has)) {
            source ?: throw PackException(PackFailure.NO_NETWORK)
            val before = pack.files.distinctBy { it.sha256 }.filter { it != file && files.has(it) }.sumOf { it.bytes }
            var failures = 0
            var wrong = 0
            while (!files.has(file)) {
                when (network()) {
                    NetworkState.NONE -> return WaitReason.NETWORK
                    NetworkState.COSTS_MONEY -> if (!anyNetwork) return WaitReason.WIFI
                    NetworkState.FREE -> Unit
                }
                val part = files.part(file)
                val start = part.length()
                mutableWork.value = PackWork.Downloading(pack.id, before + start, pack.bytes)
                try {
                    source.file(file, part) { mutableWork.value = PackWork.Downloading(pack.id, before + it, pack.bytes) }
                } catch (e: IOException) {
                    if (files.freeBytes < reserveBytes / 2) throw PackException(PackFailure.NO_SPACE, e)
                    // As long as something arrives, a bad network only needs patience.
                    failures = if (part.length() > start) 0 else failures + 1
                    if (failures >= MAX_FAILURES) return WaitReason.NETWORK
                    delay(RETRY_MILLIS * (1 shl failures))
                    continue
                }
                // The first time it may be a file that was damaged on the way, or put together from two.
                if (!files.accept(file) && ++wrong > 1) throw PackException(PackFailure.WRONG_CONTENT)
            }
        }
        return null
    }

    private suspend fun activate(pack: Pack) {
        if (!table.checking(pack.id, pack.version)) return
        mutableWork.value = PackWork.Checking(pack.id)
        val speed = try {
            check.run(pack, pack.files.associate { it.role to files.file(it) })
        } catch (e: CancellationException) {
            table.want(pack.id, pack.version, pack.manifest, anyNetwork = false)
            throw e
        } catch (e: Exception) {
            Log.w(TAG, "Check of ${pack.id} ${pack.version} failed", e)
            throw PackException(PackFailure.CHECK_FAILED, e)
        }
        table.activate(pack.id, pack.version, speed)
        tidy()
        onActive(pack.id)
    }

    /** Installs from one file that holds the signed list and the models, without a network. */
    suspend fun importFile(uri: Uri) {
        val input = try {
            context.contentResolver.openInputStream(uri)
        } catch (e: IOException) {
            null
        } catch (e: SecurityException) {
            null
        }
        (input ?: throw PackException(PackFailure.NOT_A_PACK)).use { importStream(it) }
    }

    internal suspend fun importStream(input: InputStream) {
        val wanted = oneAtATime.withLock {
            withContext(Dispatchers.IO) {
                mutableWork.value = PackWork.Importing
                try {
                    unpack(input).onEach { table.want(it.id, it.version, it.manifest, anyNetwork = false) }
                } finally {
                    mutableWork.value = PackWork.Idle
                    tidy()
                }
            }
        }
        run()
        // Its files are here, so the only reasons left are the ones that a person has to know.
        val rows = table.list()
        for (pack in wanted) {
            val row = rows.firstOrNull { it.id == pack.id && it.version == pack.version } ?: continue
            if (row.state == PackState.FAILED) throw PackException(PackFailure.valueOf(row.failure!!))
        }
    }

    private suspend fun unpack(input: InputStream): List<Pack> {
        try {
            val zip = ZipInputStream(input.buffered())
            if (zip.nextEntry?.name != LIST) throw PackException(PackFailure.NOT_A_PACK)
            val list = java.io.ByteArrayOutputStream()
            zip.copyLimited(CatalogReader.MAX_BYTES + 1L) { bytes, n -> list.write(bytes, 0, n) }
            val catalog = accept(list.toByteArray())
            val known = catalog.packs.flatMap { it.files }.associateBy { it.path }
            while (true) {
                val entry = zip.nextEntry ?: break
                // The names in the file are only compared with the list, never used as a path.
                val file = known[entry.name] ?: continue
                if (files.has(file)) continue
                if (files.freeBytes < file.bytes + reserveBytes) throw PackException(PackFailure.NO_SPACE)
                files.part(file).outputStream().use { output ->
                    zip.copyLimited(file.bytes + 1) { bytes, n -> output.write(bytes, 0, n) }
                    output.fd.sync()
                }
                if (!files.accept(file)) throw PackException(PackFailure.WRONG_CONTENT)
            }
            val complete = catalog.packs.filter { it.files.all(files::has) }
            if (complete.isEmpty()) throw PackException(PackFailure.NOT_A_PACK)
            if (complete.any { it.minAppVersion > appVersion }) throw PackException(PackFailure.OLD_APP)
            return complete
        } catch (e: IOException) { // Also if it is no zip file, or a damaged one.
            throw PackException(if (files.freeBytes < reserveBytes / 2) PackFailure.NO_SPACE else PackFailure.NOT_A_PACK, e)
        } catch (e: IllegalArgumentException) { // Names that are no text
            throw PackException(PackFailure.NOT_A_PACK, e)
        }
    }

    companion object {
        private const val TAG = "CortexPacks"
        private const val WAIT_MILLIS = 10_000L
        private const val LIST = "catalog.txt"
        private const val JOB_ID = 2
        private const val MAX_FAILURES = 3
        private const val RETRY_MILLIS = 500L

        fun networkState(context: Context): NetworkState {
            val manager = context.getSystemService(ConnectivityManager::class.java)
            val now = manager.getNetworkCapabilities(manager.activeNetwork)
            return when {
                now == null || !now.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) -> NetworkState.NONE
                now.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED) -> NetworkState.FREE
                else -> NetworkState.COSTS_MONEY
            }
        }
    }
}

/** The application object, so that a job can find the pack manager when Android starts the app only for it. */
interface PackHost {
    val packs: PackManager
}

/** Goes on with a download when the network is back, also if the app is closed. */
class PackJobService : JobService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var work: Job? = null

    override fun onStartJob(params: JobParameters): Boolean {
        val host = applicationContext as? PackHost ?: return false
        work = scope.launch { jobFinished(params, !host.packs.run()) }
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean {
        work?.cancel()
        return true
    }
}
