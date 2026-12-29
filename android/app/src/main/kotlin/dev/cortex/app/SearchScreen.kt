package dev.cortex.app

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import dev.cortex.core.Answer
import dev.cortex.data.DocumentKind
import dev.cortex.data.SearchHit

/** @param question the one that was searched, not the one that is being typed */
data class SearchResults(val question: String, val hits: List<FoundPassage>, val libraryEmpty: Boolean)

/** @param page where the best sentence is */
data class FoundPassage(val hit: SearchHit, val marks: List<IntRange>, val page: Int, val fromPicture: Boolean = false)

/** @param page where the answer is */
data class ShownAnswer(val answer: Answer, val page: Int, val fromPicture: Boolean = false)

sealed interface AnswerState {
    /** Nothing to say: no model is installed, or it was no question. */
    data object None : AnswerState
    data object Looking : AnswerState
    data object NotFound : AnswerState
    data class Found(val answers: List<ShownAnswer>) : AnswerState
}

enum class TimeFilter(val label: Int, val days: Int?) {
    ANY(R.string.time_any, null),
    WEEK(R.string.time_week, 7),
    MONTH(R.string.time_month, 30),
    YEAR(R.string.time_year, 365),
}

/** @param results null inside means that nothing was asked yet */
@Composable
fun SearchScreen(
    question: String,
    onQuestion: (String) -> Unit,
    results: Load<SearchResults?>,
    kind: KindFilter,
    onKind: (KindFilter) -> Unit,
    time: TimeFilter,
    onTime: (TimeFilter) -> Unit,
    onBack: () -> Unit,
    answers: AnswerState,
    onAnswer: (ShownAnswer) -> Unit,
    onPassage: (SearchHit) -> Unit,
) {
    Column(Modifier.fillMaxSize()) {
        SearchField(question, onQuestion, onBack)
        KindFilters(kind, onKind, Modifier.padding(vertical = 4.dp)) { TimeChip(time, onTime) }
        when (results) {
            Load.Loading -> Waiting()
            is Load.Failed -> Failed(results.retry)
            is Load.Ready -> Results(results.value, answers, onAnswer, onPassage)
        }
    }
}

@Composable
private fun SearchField(question: String, onQuestion: (String) -> Unit, onBack: () -> Unit) {
    val focus = remember { FocusRequester() }
    val focusManager = LocalFocusManager.current
    // Not when coming back from a document: then the results matter, not the keyboard.
    LaunchedEffect(Unit) { if (question.isEmpty()) focus.requestFocus() }
    Row(Modifier.padding(start = 4.dp, end = Side, top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onBack) { Icon(Icons.Back, stringResource(R.string.back)) }
        OutlinedTextField(
            question,
            onQuestion,
            Modifier.weight(1f).focusRequester(focus),
            placeholder = { Text(stringResource(R.string.search_hint)) },
            trailingIcon = if (question.isEmpty()) null else {
                { IconButton({ onQuestion(""); focus.requestFocus() }) { Icon(Icons.Close, stringResource(R.string.search_clear)) } }
            },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = { focusManager.clearFocus() }),
            colors = OutlinedTextFieldDefaults.colors(
                focusedContainerColor = MaterialTheme.colorScheme.surfaceContainer,
                unfocusedContainerColor = MaterialTheme.colorScheme.surfaceContainer,
            ),
        )
    }
}

@Composable
private fun TimeChip(time: TimeFilter, onTime: (TimeFilter) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        Chip(stringResource(time.label), time != TimeFilter.ANY, { Icon(Icons.Down, null, Modifier.size(18.dp)) }) { open = true }
        DropdownMenu(open, { open = false }) {
            TimeFilter.entries.forEach { DropdownMenuItem({ Text(stringResource(it.label)) }, { onTime(it); open = false }) }
        }
    }
}

@Composable
private fun Results(results: SearchResults?, answers: AnswerState, onAnswer: (ShownAnswer) -> Unit, onPassage: (SearchHit) -> Unit) {
    if (results == null) return Notice(null, stringResource(R.string.search_start))
    if (results.hits.isEmpty()) {
        val spoken = Modifier.semantics { liveRegion = LiveRegionMode.Polite }
        return if (results.libraryEmpty) Notice(null, stringResource(R.string.search_library_empty), spoken)
        else Notice(stringResource(R.string.search_nothing, results.question), stringResource(R.string.search_nothing_advice), spoken)
    }
    // A new question starts at the top again.
    val list = key(results.question) { rememberLazyListState() }
    LazyColumn(Modifier.fillMaxSize(), list, PaddingValues(top = 12.dp, bottom = 24.dp)) {
        item { AnswerPart(answers, onAnswer) }
        item { PartTitle(stringResource(R.string.search_found), Modifier.padding(Side, 8.dp)) }
        items(results.hits, { it.hit.chunkId }) { PassageRow(it) { onPassage(it.hit) } }
    }
}

/** What CortexAnswer found, above the passages it comes from. */
@Composable
private fun AnswerPart(state: AnswerState, onAnswer: (ShownAnswer) -> Unit) {
    if (state == AnswerState.None) return
    Column(Modifier.padding(Side, 8.dp).padding(bottom = 16.dp).semantics { liveRegion = LiveRegionMode.Polite }, Arrangement.spacedBy(12.dp)) {
        when (state) {
            AnswerState.None -> Unit
            AnswerState.Looking -> Quiet(stringResource(R.string.answer_looking))
            AnswerState.NotFound -> Quiet(stringResource(R.string.answer_none))
            is AnswerState.Found -> {
                PartTitle(stringResource(if (state.answers.size > 1) R.string.answer_two else R.string.answer_title))
                state.answers.forEach { AnswerCard(it) { onAnswer(it) } }
                Quiet(stringResource(R.string.answer_about))
            }
        }
    }
}

@Composable
private fun AnswerCard(shown: ShownAnswer, onClick: () -> Unit) {
    val hit = shown.answer.hit
    Surface(onClick, Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.medium, color = MaterialTheme.colorScheme.surfaceVariant) {
        Column(Modifier.padding(16.dp), Arrangement.spacedBy(8.dp)) {
            val text = joinLines(shown.answer.text)
            Text(marked(text, listOf(text.indices), LocalMark.current), style = MaterialTheme.typography.titleLarge)
            Column {
                Text(titleOf(hit.title), style = MaterialTheme.typography.titleSmall)
                // The date always, because two answers often differ by their age.
                val day = date(LocalContext.current, hit.capturedAt)
                Quiet("${if (hit.kind == DocumentKind.PDF) pageLabel(shown.page, shown.fromPicture) else stringResource(hit.kind.label())}, $day")
            }
        }
    }
}

/** Text from a picture can contain mistakes that look right, so it is always marked. */
@Composable
private fun pageLabel(page: Int, fromPicture: Boolean) =
    stringResource(if (fromPicture) R.string.document_page_picture else R.string.document_page, page)

@Composable
private fun PassageRow(found: FoundPassage, onClick: () -> Unit) {
    val hit = found.hit
    val snippet = remember(found) { snippet(hit.text, found.marks) }
    Column(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).padding(horizontal = Side)) {
        Column(Modifier.padding(vertical = 14.dp), Arrangement.spacedBy(6.dp)) {
            Text(titleOf(hit.title), style = MaterialTheme.typography.titleSmall)
            Quiet(
                if (hit.kind == DocumentKind.PDF) pageLabel(found.page, found.fromPicture)
                else "${stringResource(hit.kind.label())}, ${date(LocalContext.current, hit.capturedAt)}",
            )
            Text(marked(snippet.text, snippet.marks, LocalMark.current), style = MaterialTheme.typography.bodyMedium)
        }
        HorizontalDivider()
    }
}
