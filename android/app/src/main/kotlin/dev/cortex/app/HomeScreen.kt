package dev.cortex.app

import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import dev.cortex.data.DocumentInfo
import dev.cortex.data.IndexJob
import dev.cortex.indexing.IndexerState

/** @param jobs imports that are not finished, failed ones included */
data class HomeState(val recent: List<DocumentInfo>, val jobs: List<IndexJob>)

/** How many wait behind the one that is being read. */
fun List<IndexJob>.waiting(indexer: IndexerState) = count { it.failure == null } - if (indexer is IndexerState.Working) 1 else 0

@Composable
fun HomeScreen(
    state: Load<HomeState>,
    indexer: IndexerState,
    onSearch: () -> Unit,
    onDocument: (Long) -> Unit,
    onFiles: () -> Unit,
    onNote: () -> Unit,
) {
    LazyColumn(Modifier.fillMaxSize(), rememberLazyListState(), PaddingValues(top = 28.dp, bottom = 96.dp)) {
        item {
            ScreenTitle(stringResource(R.string.home_title), Modifier.padding(horizontal = Side))
            SearchButton(onSearch, Modifier.padding(Side, 16.dp))
        }
        when (state) {
            Load.Loading -> item { Waiting() }
            is Load.Failed -> item { Failed(state.retry) }
            is Load.Ready -> {
                item { ImportStatus(indexer, state.value.jobs.waiting(indexer), Modifier.padding(horizontal = Side)) }
                if (state.value.recent.isNotEmpty()) {
                    item { PartTitle(stringResource(R.string.home_recent), Modifier.padding(start = Side, end = Side, top = 24.dp, bottom = 4.dp)) }
                    items(state.value.recent, { it.id }) { DocumentRow(it) { onDocument(it.id) } }
                } else if (state.value.jobs.isEmpty()) {
                    item { EmptyLibrary(onFiles, onNote) }
                }
            }
        }
    }
}
