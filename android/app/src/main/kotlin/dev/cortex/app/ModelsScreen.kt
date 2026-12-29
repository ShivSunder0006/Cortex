package dev.cortex.app

import android.net.Uri
import android.text.format.Formatter
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import dev.cortex.packs.Fit
import dev.cortex.packs.Pack
import dev.cortex.packs.PackWork
import dev.cortex.packs.WaitReason
import kotlinx.coroutines.flow.Flow
import java.util.Locale

@Composable
fun ModelsRoute(models: Models, changes: Flow<Any>, onBack: () -> Unit) {
    val state = load(changes = changes) { models.state() }
    val work by models.packs.work.collectAsState()
    val busy by models.busy.collectAsState()
    var asking by remember { mutableStateOf<Pack?>(null) }
    // Any file, because Android does not know this kind.
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? -> uri?.let(models::importFile) }
    ModelsScreen(
        state, work, busy, onBack, models::look, { picker.launch(arrayOf("*/*")) },
        onInstall = { if (models.costsMoney()) asking = it else models.install(it, anyNetwork = false) },
        onCancel = models::cancel, onRemove = models::remove,
    )
    asking?.let { pack ->
        AlertDialog(
            { asking = null },
            title = { Text(stringResource(R.string.models_mobile_title)) },
            text = { Text(stringResource(R.string.models_mobile_text, size(pack.bytes))) },
            confirmButton = { TextButton({ asking = null; models.install(pack, true) }) { Text(stringResource(R.string.models_use_mobile)) } },
            dismissButton = { TextButton({ asking = null; models.install(pack, false) }) { Text(stringResource(R.string.models_use_wifi)) } },
        )
    }
}

@Composable
private fun size(bytes: Long) = Formatter.formatShortFileSize(LocalContext.current, bytes)

@Composable
fun ModelsScreen(
    state: Load<ModelsState>,
    work: PackWork,
    busy: Models.Busy?,
    onBack: () -> Unit,
    onLook: () -> Unit,
    onFile: () -> Unit,
    onInstall: (Pack) -> Unit,
    onCancel: (String) -> Unit,
    onRemove: (String) -> Unit,
) {
    var removing by rememberSaveable { mutableStateOf<String?>(null) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        IconButton(onBack, Modifier.padding(8.dp)) { Icon(Icons.Back, stringResource(R.string.back)) }
        Column(Modifier.padding(horizontal = Side).padding(bottom = 28.dp), Arrangement.spacedBy(28.dp)) {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                ScreenTitle(stringResource(R.string.models))
                Text(stringResource(R.string.models_about))
            }
            when (state) {
                Load.Loading -> Waiting()
                is Load.Failed -> Failed(state.retry)
                is Load.Ready -> {
                    val models = state.value
                    if (!models.canInstall) Text(stringResource(R.string.models_none), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    else {
                        models.packs.forEach { OnePack(it, work, models.canDownload, onInstall, onCancel) { removing = it.id } }
                        Sources(models, work, busy, onLook, onFile)
                    }
                }
            }
        }
    }
    removing?.let { id ->
        AlertDialog(
            { removing = null },
            title = { Text(stringResource(R.string.models_remove_title)) },
            text = { Text(stringResource(R.string.models_remove_text)) },
            confirmButton = { TextButton({ removing = null; onRemove(id) }) { Text(stringResource(R.string.remove)) } },
            dismissButton = { TextButton({ removing = null }) { Text(stringResource(R.string.cancel)) } },
        )
    }
}

@Composable
private fun OnePack(
    view: PackView,
    work: PackWork,
    canDownload: Boolean,
    onInstall: (Pack) -> Unit,
    onCancel: (String) -> Unit,
    onRemove: () -> Unit,
) = Surface(Modifier.fillMaxWidth(), MaterialTheme.shapes.medium, MaterialTheme.colorScheme.surfaceVariant) {
    Column(Modifier.padding(16.dp), Arrangement.spacedBy(12.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            PartTitle(view.id.replaceFirstChar { it.uppercase(Locale.ROOT) })
            when (view.id) {
                "core" -> Text(stringResource(R.string.models_core_about))
                "reader" -> Text(stringResource(R.string.models_reader_about))
            }
            (view.offered ?: view.installed?.pack)?.let { Quiet(stringResource(R.string.models_license, it.license)) }
        }
        view.installed?.let {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(stringResource(R.string.models_installed, size(it.pack.bytes)), style = MaterialTheme.typography.titleMedium)
                Quiet(stringResource(if (view.id == "reader") R.string.models_reader_speed else R.string.models_speed, "%.1f".format(maxOf(it.speedMillis, 100) / 1000.0)))
            }
        }
        if (view.waiting) {
            Progress(view.id, work)
            QuietButton({ onCancel(view.id) }) { Text(stringResource(R.string.cancel)) }
        } else {
            view.failure?.let {
                Text(stringResource(it.message()), color = MaterialTheme.colorScheme.error)
                if (view.installed != null) Quiet(stringResource(R.string.models_old_stays))
            }
            val offered = view.offered?.takeIf { view.installed == null || view.isUpdate }
            if (offered != null && canDownload) {
                Quiet(stringResource(view.fit.message()))
                Button({ onInstall(offered) }, enabled = view.fit != Fit.NO_SPACE && view.fit != Fit.NOT_SUPPORTED) {
                    Text(stringResource(if (view.isUpdate) R.string.models_update else R.string.models_download, size(offered.bytes)))
                }
            }
        }
        if (view.installed != null) QuietButton(onRemove) { Text(stringResource(R.string.remove)) }
    }
}

/** On a card, where the usual second button has the color of the ground. */
@Composable
private fun QuietButton(onClick: () -> Unit, content: @Composable RowScope.() -> Unit) = OutlinedButton(
    onClick,
    border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
    colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.onSurface),
    content = content,
)

@Composable
private fun Progress(id: String, work: PackWork) = Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
    when {
        work is PackWork.Downloading && work.id == id -> {
            LinearProgressIndicator({ work.done.toFloat() / work.total }, Modifier.fillMaxWidth())
            Quiet(stringResource(R.string.models_progress, size(work.done), size(work.total)))
        }
        work is PackWork.Checking && work.id == id -> {
            LinearProgressIndicator(Modifier.fillMaxWidth())
            Quiet(stringResource(R.string.models_checking))
        }
        work is PackWork.Waiting && work.id == id ->
            Text(stringResource(if (work.reason == WaitReason.WIFI) R.string.models_wait_wifi else R.string.models_wait_network))
        else -> Quiet(stringResource(R.string.models_starting))
    }
}

/** Where models come from: the internet or a file. */
@Composable
private fun Sources(models: ModelsState, work: PackWork, busy: Models.Busy?, onLook: () -> Unit, onFile: () -> Unit) =
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (models.canDownload) {
            val looking = busy == Models.Busy.LIST
            val label = if (looking) R.string.models_looking else if (models.packs.isEmpty()) R.string.models_look else R.string.models_look_again
            if (models.packs.isEmpty()) Button(onLook, enabled = !looking) { Text(stringResource(label)) }
            else FilledTonalButton(onLook, enabled = !looking) { Text(stringResource(label)) }
            Quiet(stringResource(R.string.models_look_about))
        }
        val importing = work == PackWork.Importing
        FilledTonalButton(onFile, enabled = !importing) {
            Text(stringResource(if (importing) R.string.models_importing else R.string.models_from_file))
        }
        Quiet(stringResource(R.string.models_from_file_about))
    }

private fun Fit.message(): Int = when (this) {
    Fit.GOOD -> R.string.fit_good
    Fit.LITTLE_MEMORY -> R.string.fit_memory
    Fit.NO_SPACE -> R.string.fit_space
    Fit.NOT_SUPPORTED -> R.string.fit_not
}
