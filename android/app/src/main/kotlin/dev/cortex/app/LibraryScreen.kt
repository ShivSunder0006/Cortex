package dev.cortex.app

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.cortex.data.DocumentInfo
import dev.cortex.data.IndexJob
import dev.cortex.indexing.IndexerState
import dev.cortex.parser.ParseFailure

/** @param documents what the filter lets through, @param empty true if there is nothing at all, whatever the filter */
data class LibraryState(val documents: List<DocumentInfo>, val jobs: List<IndexJob>, val empty: Boolean)

@Composable
fun LibraryScreen(
    state: Load<LibraryState>,
    indexer: IndexerState,
    filter: KindFilter,
    onFilter: (KindFilter) -> Unit,
    onSearch: () -> Unit,
    onDocument: (Long) -> Unit,
    onRetry: (IndexJob) -> Unit,
    onRemove: (IndexJob) -> Unit,
    onFiles: () -> Unit,
    onNote: () -> Unit,
) {
    LazyColumn(Modifier.fillMaxSize(), rememberLazyListState(), PaddingValues(top = 28.dp, bottom = 96.dp)) {
        item {
            ScreenTitle(stringResource(R.string.library), Modifier.padding(horizontal = Side))
            SearchButton(onSearch, Modifier.padding(start = Side, end = Side, top = 16.dp, bottom = 8.dp))
        }
        when (state) {
            Load.Loading -> item { Waiting() }
            is Load.Failed -> item { Failed(state.retry) }
            is Load.Ready -> content(state.value, indexer, filter, onFilter, onDocument, onRetry, onRemove, onFiles, onNote)
        }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.content(
    state: LibraryState,
    indexer: IndexerState,
    filter: KindFilter,
    onFilter: (KindFilter) -> Unit,
    onDocument: (Long) -> Unit,
    onRetry: (IndexJob) -> Unit,
    onRemove: (IndexJob) -> Unit,
    onFiles: () -> Unit,
    onNote: () -> Unit,
) {
    if (!state.empty) item { KindFilters(filter, onFilter) }
    item { ImportStatus(indexer, state.jobs.waiting(indexer), Modifier.padding(Side, 8.dp)) }
    items(state.jobs.filter { it.failure != null }, { "job ${it.id}" }) { FailedImport(it, onRetry, onRemove) }
    items(state.documents, { it.id }) { DocumentRow(it) { onDocument(it.id) } }
    if (state.empty && state.jobs.isEmpty()) {
        item { EmptyLibrary(onFiles, onNote) }
    } else if (!state.empty && state.documents.isEmpty()) {
        item { Notice(null, stringResource(R.string.filter_empty)) }
    }
}

@Composable
private fun FailedImport(job: IndexJob, onRetry: (IndexJob) -> Unit, onRemove: (IndexJob) -> Unit) {
    val reason = ParseFailure.entries.firstOrNull { it.name == job.failure } ?: ParseFailure.CRASHED
    Column(Modifier.padding(start = Side, end = Side, top = 12.dp)) {
        Text(titleOf(job.title), style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
        Text(stringResource(reason.message), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        FlowRow(Modifier.offset(x = (-12).dp)) {
            // A damaged or locked file would only fail again.
            if (reason == ParseFailure.CRASHED || reason == ParseFailure.TIMEOUT) {
                TextButton({ onRetry(job) }) { Text(stringResource(R.string.retry)) }
            }
            TextButton({ onRemove(job) }) { Text(stringResource(R.string.remove)) }
        }
        HorizontalDivider()
    }
}
