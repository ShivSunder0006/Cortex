package dev.cortex.app

import android.net.Uri
import android.util.Log
import dev.cortex.data.PackState
import dev.cortex.packs.Fit
import dev.cortex.packs.InstalledPack
import dev.cortex.packs.NetworkState
import dev.cortex.packs.Pack
import dev.cortex.packs.PackException
import dev.cortex.packs.PackFailure
import dev.cortex.packs.PackManager
import dev.cortex.packs.Phone
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/** @param offered the version in the list, if there is one. @param waiting being installed, or waiting for it */
data class PackView(
    val id: String,
    val offered: Pack?,
    val installed: InstalledPack?,
    val waiting: Boolean,
    val failure: PackFailure?,
    val fit: Fit,
) {
    val isUpdate get() = installed != null && offered != null && offered.version > installed.pack.version
}

/** @param canInstall false if this build has no key for packs */
data class ModelsState(val packs: List<PackView>, val canInstall: Boolean, val canDownload: Boolean)

/** What a person does on the Models screen. It runs here, because turning the phone would end the work of a screen. */
class Models(private val app: CortexApplication) {
    enum class Busy { LIST, REMOVING }

    val packs: PackManager get() = app.packs
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val mutableMessages = MutableSharedFlow<Int>(extraBufferCapacity = 16, onBufferOverflow = BufferOverflow.DROP_OLDEST)
    private val mutableBusy = MutableStateFlow<Busy?>(null)
    val messages: SharedFlow<Int> = mutableMessages
    val busy: StateFlow<Busy?> = mutableBusy

    fun state(): ModelsState {
        val rows = packs.rows()
        val offered = packs.catalog()?.packs.orEmpty().groupBy { it.id }.mapValues { (_, versions) -> versions.maxBy { it.version } }
        val phone = Phone.of(app, app.packFolder.parentFile!!)
        val views = (offered.keys + rows.map { it.id }).distinct().map { id ->
            val other = rows.firstOrNull { it.id == id && it.state != PackState.ACTIVE }
            PackView(
                id, offered[id], packs.active(id),
                waiting = other != null && other.state != PackState.FAILED,
                failure = other?.failure?.let { name -> PackFailure.entries.firstOrNull { it.name == name } ?: PackFailure.UNKNOWN },
                fit = offered[id]?.let(phone::fit) ?: Fit.GOOD,
            )
        }
        return ModelsState(views, packs.canInstall, packs.canDownload)
    }

    fun storedBytes(): Long = app.packFolder.listFiles().orEmpty().sumOf { it.length() }

    fun costsMoney() = PackManager.networkState(app) == NetworkState.COSTS_MONEY

    fun look() = act(R.string.models_list_done, Busy.LIST) { packs.refresh() }
    fun install(pack: Pack, anyNetwork: Boolean) = act(null) { packs.install(pack, anyNetwork) }
    fun cancel(id: String) = act(null) { packs.cancel(id) }
    fun remove(id: String) = act(R.string.models_removed, Busy.REMOVING) { packs.remove(id) }
    fun importFile(uri: Uri) = act(R.string.models_done) { packs.importFile(uri) }

    private fun act(done: Int?, busy: Busy? = null, block: suspend () -> Unit) {
        scope.launch {
            if (busy != null && !mutableBusy.compareAndSet(null, busy)) return@launch
            val message = try {
                block()
                done
            } catch (e: PackException) {
                e.reason.message()
            } catch (e: Exception) {
                Log.w("Cortex", "Work on models failed", e)
                R.string.pack_unknown
            } finally {
                if (busy != null) mutableBusy.value = null
            }
            message?.let { mutableMessages.emit(it) }
        }
    }
}

fun PackFailure.message(): Int = when (this) {
    PackFailure.NOT_SIGNED -> R.string.pack_not_signed
    PackFailure.OLD_LIST -> R.string.pack_old_list
    PackFailure.OLD_APP -> R.string.pack_old_app
    PackFailure.NO_NETWORK -> R.string.pack_no_network
    PackFailure.SERVER -> R.string.pack_server
    PackFailure.WRONG_CONTENT -> R.string.pack_wrong_content
    PackFailure.NO_SPACE -> R.string.pack_no_space
    PackFailure.NOT_A_PACK -> R.string.pack_not_a_pack
    PackFailure.CHECK_FAILED, PackFailure.CHECK_CRASHED -> R.string.pack_check_failed
    PackFailure.FILE_LOST -> R.string.pack_file_lost
    PackFailure.UNKNOWN -> R.string.pack_unknown
}
