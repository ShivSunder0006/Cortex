package dev.cortex.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.cortex.data.DocumentInfo
import dev.cortex.data.DocumentKind
import dev.cortex.indexing.IndexerState

/** Space between the content and the sides of the screen. */
val Side = 20.dp

@Composable
fun ScreenTitle(text: String, modifier: Modifier = Modifier) =
    Text(text, modifier.semantics { heading() }, style = MaterialTheme.typography.headlineLarge)

@Composable
fun PartTitle(text: String, modifier: Modifier = Modifier) =
    Text(text, modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)

@Composable
fun Quiet(text: String, modifier: Modifier = Modifier, align: TextAlign = TextAlign.Start) =
    Text(text, modifier, MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall, textAlign = align)

/** Looks like a field, and opens the search. */
@Composable
fun SearchButton(onClick: () -> Unit, modifier: Modifier = Modifier) {
    Surface(
        onClick,
        modifier.fillMaxWidth().semantics { },
        shape = MaterialTheme.shapes.medium,
        color = MaterialTheme.colorScheme.surfaceContainer,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
    ) {
        Row(
            Modifier.heightIn(min = 52.dp).padding(horizontal = 16.dp, vertical = 8.dp),
            Arrangement.spacedBy(12.dp),
            Alignment.CenterVertically,
        ) {
            Icon(Icons.Search, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(stringResource(R.string.search_hint), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyLarge)
        }
    }
}

/** The groups that a person can filter by. */
enum class KindFilter(val label: Int, val kinds: Set<DocumentKind>) {
    ALL(R.string.filter_all, emptySet()),
    PDF(R.string.filter_pdf, setOf(DocumentKind.PDF)),
    NOTES(R.string.filter_notes, setOf(DocumentKind.NOTE)),
    TEXT(R.string.filter_text, setOf(DocumentKind.TEXT, DocumentKind.MARKDOWN)),
    WEB(R.string.filter_web, setOf(DocumentKind.WEB)),
}

@Composable
fun KindFilters(selected: KindFilter, onSelect: (KindFilter) -> Unit, modifier: Modifier = Modifier, first: @Composable () -> Unit = {}) {
    Row(modifier.horizontalScroll(rememberScrollState()).padding(horizontal = Side), Arrangement.spacedBy(8.dp)) {
        first()
        KindFilter.entries.forEach { filter -> Chip(stringResource(filter.label), filter == selected) { onSelect(filter) } }
    }
}

@Composable
fun Chip(label: String, selected: Boolean, trailing: (@Composable () -> Unit)? = null, onClick: () -> Unit) = FilterChip(
    selected,
    onClick,
    label = { Text(label, Modifier.padding(vertical = 8.dp), style = MaterialTheme.typography.bodySmall) },
    trailingIcon = trailing,
    shape = MaterialTheme.shapes.small,
    border = null,
    colors = FilterChipDefaults.filterChipColors(
        containerColor = MaterialTheme.colorScheme.surfaceVariant,
        labelColor = MaterialTheme.colorScheme.onSurface,
        iconColor = MaterialTheme.colorScheme.onSurface,
        selectedContainerColor = MaterialTheme.colorScheme.primary,
        selectedLabelColor = MaterialTheme.colorScheme.onPrimary,
        selectedTrailingIconColor = MaterialTheme.colorScheme.onPrimary,
    ),
)

@Composable
fun titleOf(title: String) = title.ifBlank { stringResource(R.string.untitled) }

@Composable
fun DocumentRow(document: DocumentInfo, onClick: () -> Unit) {
    Column(Modifier.clickable(role = Role.Button, onClick = onClick).padding(horizontal = Side)) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 72.dp).padding(vertical = 10.dp),
            Arrangement.spacedBy(16.dp),
            Alignment.CenterVertically,
        ) {
            Icon(document.kind.icon(), null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
            Column(Modifier.weight(1f), Arrangement.spacedBy(2.dp)) {
                Text(titleOf(document.title), style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Quiet(document.about(LocalContext.current))
                if (document.pagesWithoutText > 0) {
                    Quiet(pluralStringResource(R.plurals.pages_without_text, document.pagesWithoutText, document.pagesWithoutText))
                }
            }
        }
        HorizontalDivider()
    }
}

/** What the import does right now. Nothing if there is nothing to say. @param waiting without the one that is being read */
@Composable
fun ImportStatus(state: IndexerState, waiting: Int, modifier: Modifier = Modifier) {
    val (title, about) = when (state) {
        IndexerState.Idle -> return
        is IndexerState.Paused -> stringResource(state.reason.message()) to null
        is IndexerState.Preparing -> stringResource(R.string.preparing) to pluralStringResource(R.plurals.preparing_left, state.left, state.left)
        is IndexerState.Working -> stringResource(R.string.reading, titleOf(state.title)) to
            if (state.pages == 0) stringResource(R.string.reading_started)
            else pluralStringResource(R.plurals.reading_pages, state.pages, state.pages)
    }
    Surface(modifier.fillMaxWidth(), MaterialTheme.shapes.medium, MaterialTheme.colorScheme.surfaceVariant) {
        Column(Modifier.padding(16.dp, 12.dp), Arrangement.spacedBy(2.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium, maxLines = 3, overflow = TextOverflow.Ellipsis)
            about?.let { Quiet(it) }
            if (waiting > 0) Quiet(pluralStringResource(R.plurals.waiting, waiting, waiting))
        }
    }
}

@Composable
fun Waiting(modifier: Modifier = Modifier) =
    Box(modifier.fillMaxWidth().padding(48.dp), Alignment.Center) { CircularProgressIndicator() }

/** An empty or failed screen: what is the matter, and what can be done. */
@Composable
fun Notice(title: String?, text: String, modifier: Modifier = Modifier, actions: @Composable ColumnScope.() -> Unit = {}) {
    Column(modifier.fillMaxWidth().padding(Side, 32.dp), Arrangement.spacedBy(12.dp)) {
        title?.let { PartTitle(it) }
        Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant)
        actions()
    }
}

@Composable
fun Failed(retry: () -> Unit, text: String = stringResource(R.string.load_failed)) =
    Notice(null, text) { Button(retry) { Text(stringResource(R.string.retry)) } }

@Composable
fun EmptyLibrary(onFiles: () -> Unit, onNote: () -> Unit) =
    Notice(stringResource(R.string.empty_title), stringResource(R.string.empty_text)) {
        Button(onFiles) { Text(stringResource(R.string.add_files)) }
        FilledTonalButton(onNote) { Text(stringResource(R.string.add_note)) }
        Quiet(stringResource(R.string.add_share_about))
    }

@Composable
fun AddButton(onClick: () -> Unit) = ExtendedFloatingActionButton(
    onClick,
    shape = MaterialTheme.shapes.large,
    containerColor = MaterialTheme.colorScheme.primary,
    contentColor = MaterialTheme.colorScheme.onPrimary,
) {
    Icon(Icons.Add, null)
    Spacer(Modifier.width(10.dp))
    Text(stringResource(R.string.add))
}

/** [text] with amber behind the [places]. */
fun marked(text: String, places: List<IntRange>, color: Color): AnnotatedString = AnnotatedString(
    text,
    places.filter { it.first >= 0 && it.last < text.length && !it.isEmpty() }
        .map { AnnotatedString.Range(SpanStyle(background = color), it.first, it.last + 1) },
)
