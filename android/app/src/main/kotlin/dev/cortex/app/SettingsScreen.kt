package dev.cortex.app

import android.text.format.Formatter
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.cortex.data.StorageUse

data class SettingsState(val storage: StorageUse, val modelBytes: Long, val appBytes: Long, val version: String, val byMeaning: Boolean)

@Composable
fun SettingsScreen(state: Load<SettingsState>, onModels: () -> Unit, onLicenses: () -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Side, 28.dp), Arrangement.spacedBy(28.dp)) {
        ScreenTitle(stringResource(R.string.settings))
        Group(R.string.settings_models) {
            if ((state as? Load.Ready)?.value?.byMeaning == true) Fact(stringResource(R.string.settings_meaning), stringResource(R.string.settings_meaning_about))
            else Fact(stringResource(R.string.settings_keywords), stringResource(R.string.settings_keywords_about))
            FilledTonalButton(onModels) { Text(stringResource(R.string.models)) }
        }
        Group(R.string.settings_privacy) {
            Fact(stringResource(R.string.settings_offline), stringResource(R.string.settings_offline_about))
        }
        when (state) {
            Load.Loading -> Waiting()
            is Load.Failed -> Group(R.string.settings_storage) { Failed(state.retry) }
            is Load.Ready -> {
                Group(R.string.settings_storage) {
                    Size(R.string.settings_storage_documents, state.value.storage.documentBytes)
                    Size(R.string.settings_storage_index, state.value.storage.indexBytes)
                    if (state.value.modelBytes > 0) Size(R.string.models, state.value.modelBytes)
                    Size(R.string.settings_storage_app, state.value.appBytes)
                }
            }
        }
        Group(R.string.settings_about) {
            (state as? Load.Ready)?.let { Fact(stringResource(R.string.settings_version), it.value.version) }
            FilledTonalButton(onLicenses) { Text(stringResource(R.string.licenses)) }
        }
    }
}

@Composable
private fun Group(title: Int, content: @Composable ColumnScope.() -> Unit) = Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
    PartTitle(stringResource(title))
    content()
}

@Composable
private fun Fact(title: String, about: String) = Column(Modifier.semantics(mergeDescendants = true) {}, Arrangement.spacedBy(2.dp)) {
    Text(title, style = MaterialTheme.typography.titleMedium)
    Quiet(about)
}

@Composable
private fun Size(title: Int, bytes: Long) = Row(Modifier.fillMaxWidth().semantics(mergeDescendants = true) {}, Arrangement.spacedBy(16.dp)) {
    Text(stringResource(title), Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
    Text(Formatter.formatShortFileSize(LocalContext.current, bytes), color = MaterialTheme.colorScheme.onSurfaceVariant)
}
