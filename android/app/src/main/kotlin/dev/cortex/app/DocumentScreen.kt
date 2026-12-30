package dev.cortex.app

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.cortex.data.DocumentInfo
import dev.cortex.data.PageTurn

/**
 * @param matches the sentences or the answer that are marked, as places in the whole document, in the order of the document
 * @param incomplete true if letters are missing in the file
 * @param turns pages that were turned by hand, or null if pages cannot be read again
 */
data class DocumentState(val info: DocumentInfo, val parts: List<Part>, val matches: List<IntRange>, val firstMatch: Int, val incomplete: Boolean, val turns: Map<Int, PageTurn>? = null)

/**
 * @param state null inside means that the document was deleted
 * @param onTurn page number, and the quarters clockwise that bring its top up, or -1 to find that out
 */
@Composable
fun DocumentScreen(state: Load<DocumentState?>, onBack: () -> Unit, onDelete: () -> Unit, onTurn: (Int, Int) -> Unit = { _, _ -> }) {
    val document = (state as? Load.Ready)?.value
    val list = rememberLazyListState()
    var match by rememberSaveable { mutableIntStateOf(-1) }
    if (match == -1 && document != null) match = document.firstMatch
    // There can be fewer after a page was read again.
    if (document != null) match = match.coerceIn(0, maxOf(0, document.matches.lastIndex))
    var turning by rememberSaveable { mutableIntStateOf(0) }
    Column(Modifier.fillMaxSize()) {
        TopBar(document, list, onBack, onDelete)
        Box(Modifier.weight(1f)) {
            when (state) {
                Load.Loading -> Waiting()
                is Load.Failed -> Failed(state.retry)
                is Load.Ready -> when {
                    document == null -> Notice(null, stringResource(R.string.document_gone))
                    document.parts.isEmpty() -> Notice(null, stringResource(R.string.document_empty))
                    else -> Pages(document, document.matches.getOrNull(match), list) { turning = it }
                }
            }
        }
        if (document != null && document.matches.isNotEmpty()) {
            val count = document.matches.size
            MatchBar(match + 1, count, { match = (match + count - 1) % count }, { match = (match + 1) % count })
        }
    }
    if (turning > 0 && document != null) {
        TurnDialog(turning, document.turns?.get(turning)?.quarters ?: AUTOMATIC, { turning = 0 }) { onTurn(turning, it); turning = 0 }
    }
}

private const val AUTOMATIC = -1

/** Asks for what a person sees in the original. The page itself cannot be shown here: only the parser process opens files. */
@Composable
private fun TurnDialog(page: Int, now: Int, onDismiss: () -> Unit, onTurn: (Int) -> Unit) {
    var chosen by rememberSaveable { mutableIntStateOf(now) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.turn_title, page)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(stringResource(R.string.turn_text), Modifier.padding(bottom = 12.dp))
                Column(Modifier.selectableGroup()) {
                    // With the top on the left, a quarter clockwise brings it up.
                    listOf(AUTOMATIC to R.string.turn_automatic, 0 to R.string.turn_up, 1 to R.string.turn_left, 3 to R.string.turn_right, 2 to R.string.turn_down).forEach { (quarters, label) ->
                        Row(
                            Modifier.fillMaxWidth().selectable(chosen == quarters, role = Role.RadioButton) { chosen = quarters }.heightIn(min = 48.dp),
                            Arrangement.spacedBy(12.dp),
                            Alignment.CenterVertically,
                        ) {
                            RadioButton(chosen == quarters, null)
                            Text(stringResource(label))
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton({ onTurn(chosen) }) { Text(stringResource(R.string.turn_confirm)) } },
        dismissButton = { TextButton(onDismiss) { Text(stringResource(R.string.cancel)) } },
    )
}

@Composable
private fun TopBar(document: DocumentState?, list: LazyListState, onBack: () -> Unit, onDelete: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    var asking by rememberSaveable { mutableStateOf(false) }
    // The page a quarter down the screen, where a marked sentence is put. At the very top there may be a last line of the page before.
    val page by remember(document) {
        derivedStateOf {
            val item = list.layoutInfo.run { visibleItemsInfo.lastOrNull { it.offset <= viewportSize.height / 4 } }
            document?.parts?.getOrNull(((item?.index ?: 0) - LEADING).coerceAtLeast(0))?.page ?: 1
        }
    }
    Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
        Column {
            Row(Modifier.fillMaxWidth().heightIn(min = 72.dp).padding(4.dp, 8.dp), Arrangement.spacedBy(4.dp), Alignment.CenterVertically) {
                IconButton(onBack) { Icon(Icons.Back, stringResource(R.string.back)) }
                Column(Modifier.weight(1f)) {
                    if (document != null) {
                        Text(
                            titleOf(document.info.title), Modifier.semantics { heading() },
                            style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis,
                        )
                        Quiet(
                            if (document.info.pages > 1) stringResource(R.string.document_page_of, page, document.info.pages)
                            else document.info.about(LocalContext.current),
                        )
                    }
                }
                if (document != null) {
                    Box {
                        IconButton({ menu = true }) { Icon(Icons.More, stringResource(R.string.document_more)) }
                        DropdownMenu(menu, { menu = false }) {
                            DropdownMenuItem({ Text(stringResource(R.string.document_delete)) }, { menu = false; asking = true })
                        }
                    }
                }
            }
            HorizontalDivider()
        }
    }
    if (asking && document != null) {
        AlertDialog(
            onDismissRequest = { asking = false },
            title = { Text(stringResource(R.string.document_delete_title)) },
            text = { Text(stringResource(R.string.document_delete_text, titleOf(document.info.title))) },
            confirmButton = {
                TextButton({ asking = false; onDelete() }, colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.error)) {
                    Text(stringResource(R.string.document_delete))
                }
            },
            dismissButton = { TextButton({ asking = false }) { Text(stringResource(R.string.cancel)) } },
        )
    }
}

@Composable
private fun Pages(document: DocumentState, match: IntRange?, list: LazyListState, onTurn: (Int) -> Unit) {
    val target = remember(document.parts, match) {
        if (match == null) -1 else document.parts.indexOfLast { it is Part.Block && it.start <= match.first }
    }
    // Which match the list has already moved to. Kept, so that turning the phone does not move it again.
    var shown by rememberSaveable { mutableIntStateOf(-1) }
    // How far down in its part the marked sentence begins. Known only after the part was measured.
    var lineTop by remember(match) { mutableStateOf<Float?>(null) }
    LaunchedEffect(match, lineTop) {
        if (match == null || target < 0 || shown == match.first) return@LaunchedEffect
        val top = lineTop
        if (top == null) {
            list.scrollToItem(target + LEADING)
        } else {
            list.scrollToItem(target + LEADING, top.toInt() - list.layoutInfo.viewportSize.height / 4)
            shown = match.first
        }
    }
    SelectionContainer {
        LazyColumn(Modifier.fillMaxSize(), list, PaddingValues(24.dp, 20.dp)) {
            item {
                if (document.incomplete) Quiet(stringResource(R.string.document_incomplete), Modifier.padding(bottom = 16.dp))
            }
            itemsIndexed(document.parts) { i, part ->
                when (part) {
                    is Part.PageNumber -> Quiet(stringResource(R.string.document_page, part.page), Modifier.padding(top = 12.dp, bottom = 8.dp).semantics { heading() })
                    is Part.PageNote -> Column(Modifier.padding(bottom = 18.dp)) {
                        Quiet(stringResource(pageNote(part.state)))
                        if (document.turns != null && part.state in setOf("SCAN", "RECOGNIZED")) {
                            if (document.turns[part.page]?.waiting == true) Quiet(stringResource(R.string.turn_waiting), Modifier.padding(top = 8.dp))
                            else TextButton({ onTurn(part.page) }, contentPadding = PaddingValues(0.dp)) { Text(stringResource(R.string.turn_page)) }
                        }
                    }
                    is Part.Block -> {
                        val end = part.start + part.text.length
                        val mark = match?.let { maxOf(it.first, part.start) - part.start..minOf(it.last, end - 1) - part.start }
                        Text(
                            marked(part.text, listOfNotNull(mark), LocalMark.current),
                            Modifier.padding(bottom = if (part.gap) 18.dp else 0.dp),
                            style = Reading,
                            onTextLayout = { layout ->
                                if (i == target && mark != null) {
                                    val letter = mark.first.coerceIn(0, part.text.length)
                                    lineTop = layout.getLineTop(layout.getLineForOffset(letter))
                                }
                            },
                        )
                    }
                }
            }
        }
    }
}

/** Items in the list before the first part. */
private const val LEADING = 1

private fun pageNote(state: String) = when (state) {
    "SCAN" -> R.string.page_scan
    "RECOGNIZED" -> R.string.page_recognized
    "UNREADABLE" -> R.string.page_unreadable
    else -> R.string.page_damaged
}

@Composable
private fun MatchBar(number: Int, count: Int, onPrevious: () -> Unit, onNext: () -> Unit) {
    Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
        Column {
            HorizontalDivider()
            Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).padding(start = 24.dp, end = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.document_match, number, count), Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
                IconButton(onPrevious, enabled = count > 1) { Icon(Icons.Up, stringResource(R.string.document_previous)) }
                IconButton(onNext, enabled = count > 1) { Icon(Icons.Down, stringResource(R.string.document_next)) }
            }
        }
    }
}
