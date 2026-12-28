package dev.cortex.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

/** Android refuses to keep more than about 1 MB while an app is in the background. A longer text only lives in memory. */
private val Draft = Saver<MutableState<String>, String>({ it.value.takeIf { text -> text.length <= 100_000 } }, { mutableStateOf(it) })

@Composable
fun NoteScreen(onSave: (String) -> Unit, onBack: () -> Unit) {
    var text by rememberSaveable(saver = Draft) { mutableStateOf("") }
    var asking by rememberSaveable { mutableStateOf(false) }
    val leave = { if (text.isBlank()) onBack() else asking = true }
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) { focus.requestFocus() }
    BackHandler(onBack = leave)
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().heightIn(min = 72.dp).padding(start = 4.dp, end = Side), Arrangement.spacedBy(4.dp), Alignment.CenterVertically) {
            IconButton(leave) { Icon(Icons.Back, stringResource(R.string.back)) }
            Text(stringResource(R.string.note_title), Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleLarge)
            Button({ onSave(text) }, enabled = text.isNotBlank()) { Text(stringResource(R.string.note_save)) }
        }
        TextField(
            text,
            { text = it },
            Modifier.fillMaxWidth().weight(1f).padding(horizontal = 4.dp).focusRequester(focus),
            textStyle = Reading,
            placeholder = { Text(stringResource(R.string.note_hint), style = Reading) },
            colors = TextFieldDefaults.colors(
                focusedContainerColor = Color.Transparent, unfocusedContainerColor = Color.Transparent,
                focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
            ),
        )
    }
    if (asking) {
        AlertDialog(
            onDismissRequest = { asking = false },
            title = { Text(stringResource(R.string.note_discard_title)) },
            confirmButton = { TextButton({ asking = false; onBack() }) { Text(stringResource(R.string.note_discard)) } },
            dismissButton = { TextButton({ asking = false }) { Text(stringResource(R.string.note_keep)) } },
        )
    }
}
