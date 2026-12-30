package dev.cortex.app

import android.content.Context
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import dev.cortex.core.Answers
import dev.cortex.data.DocumentKind
import dev.cortex.data.IndexJob
import dev.cortex.data.SearchFilter
import dev.cortex.indexing.Importer
import dev.cortex.indexing.Indexing
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.concurrent.TimeUnit

private enum class Screen { HOME, LIBRARY, SETTINGS, SEARCH, NOTE, DOCUMENT, MODELS, LICENSES, LICENSE }

/**
 * @param chunkId and @param question say why a document was opened. 0 and empty if it was picked from a list
 * @param question is the name of the library on the license screen
 * @param from and @param to where the answer is, if one was tapped. Otherwise 0
 */
private data class Route(val screen: Screen, val documentId: Long = 0, val chunkId: Long = 0, val question: String = "", val from: Int = 0, val to: Int = 0)

/** The screens that are open, the visible one last. Home is always the first. */
private val Routes = listSaver<MutableState<List<Route>>, Any>(
    { routes -> routes.value.flatMap { listOf(it.screen.name, it.documentId, it.chunkId, it.question, it.from, it.to) } },
    { saved ->
        mutableStateOf(saved.chunked(6) { Route(Screen.valueOf(it[0] as String), it[1] as Long, it[2] as Long, it[3] as String, it[4] as Int, it[5] as Int) })
    },
)

@Composable
fun CortexApp() {
    val context = LocalContext.current
    val app = context.applicationContext as CortexApplication
    when (val opened = load { Indexing.get(context).also(Indexing::start).also { app.packs.start(); app.libraryIsOpen() } }) {
        Load.Loading -> Unit // Usually too short to show anything.
        is Load.Failed -> Box(Modifier.safeDrawingPadding()) { Failed(opened.retry, stringResource(R.string.open_failed)) }
        is Load.Ready -> Screens(opened.value, app.models)
    }
}

@Composable
private fun Screens(indexing: Indexing, models: Models) {
    val context = LocalContext.current
    var routes by rememberSaveable(saver = Routes) { mutableStateOf(listOf(Route(Screen.HOME))) }
    var adding by rememberSaveable { mutableStateOf(false) }
    val saved = rememberSaveableStateHolder()
    val messages = remember { SnackbarHostState() }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { if (it.isNotEmpty()) indexing.importFiles(it) }

    fun keyOf(index: Int) = "$index ${routes[index].screen}"
    fun back() {
        saved.removeState(keyOf(routes.lastIndex))
        routes = routes.dropLast(1)
    }
    fun open(route: Route) { routes = routes + route }
    fun tab(screen: Screen) { routes = listOf(Route(Screen.HOME), Route(screen)).distinct() }
    val pickFiles = { picker.launch(Importer.MIME_TYPES) }
    val writeNote = { open(Route(Screen.NOTE)) }

    LaunchedEffect(indexing) { indexing.events.collect { messages.showSnackbar(it.message(context)) } }
    LaunchedEffect(models) { models.messages.collect { messages.showSnackbar(context.getString(it)) } }
    BackHandler(routes.size > 1) { back() }

    val current = routes.last()
    val isTab = current.screen in listOf(Screen.HOME, Screen.LIBRARY, Screen.SETTINGS)
    Scaffold(
        snackbarHost = { SnackbarHost(messages) },
        contentWindowInsets = WindowInsets.safeDrawing,
        bottomBar = { if (isTab) Tabs(current.screen, ::tab) },
        floatingActionButton = { if (current.screen == Screen.HOME || current.screen == Screen.LIBRARY) AddButton { adding = true } },
    ) { padding ->
        Box(Modifier.padding(padding).consumeWindowInsets(padding)) {
            saved.SaveableStateProvider(keyOf(routes.lastIndex)) {
                when (current.screen) {
                    Screen.HOME -> Home(indexing, { open(Route(Screen.SEARCH)) }, { open(Route(Screen.DOCUMENT, it)) }, pickFiles, writeNote)
                    Screen.LIBRARY -> LibraryTab(indexing, { open(Route(Screen.SEARCH)) }, { open(Route(Screen.DOCUMENT, it)) }, pickFiles, writeNote)
                    Screen.SETTINGS -> SettingsScreen(load(changes = indexing.database.changes) { settings(context, indexing, models) }, { open(Route(Screen.MODELS)) }, { open(Route(Screen.LICENSES)) })
                    Screen.LICENSES -> LicensesScreen(load { components(context.assets) }, ::back) { open(Route(Screen.LICENSE, question = it.name)) }
                    Screen.LICENSE -> LicenseScreen(
                        current.question,
                        load(current) { licenseText(context.assets, components(context.assets).first { it.name == current.question }.text!!) },
                        ::back,
                    )
                    Screen.MODELS -> ModelsRoute(models, indexing.database.changes, ::back)
                    Screen.SEARCH -> Search(indexing, ::back, ::open)
                    Screen.NOTE -> NoteScreen({ indexing.saveNote(it); back() }, ::back)
                    Screen.DOCUMENT -> DocumentScreen(
                        load(current, changes = indexing.database.changes) { document(indexing, current) },
                        ::back,
                        onDelete = { indexing.delete(current.documentId); back() },
                        onTurn = { page, quarters -> indexing.turnPage(current.documentId, page, quarters) },
                    )
                }
            }
        }
    }
    if (adding) AddSheet({ adding = false }, pickFiles, writeNote)
}

@Composable
private fun Tabs(current: Screen, onSelect: (Screen) -> Unit) = NavigationBar {
    listOf(
        Triple(Screen.HOME, R.string.home, Icons.Home),
        Triple(Screen.LIBRARY, R.string.library, Icons.Library),
        Triple(Screen.SETTINGS, R.string.settings, Icons.Settings),
    ).forEach { (screen, label, icon) ->
        NavigationBarItem(screen == current, { onSelect(screen) }, { Icon(icon, null) }, label = { Text(stringResource(label)) })
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AddSheet(onDismiss: () -> Unit, onFiles: () -> Unit, onNote: () -> Unit) = ModalBottomSheet(onDismiss) {
    Column(Modifier.navigationBarsPadding().padding(bottom = 16.dp)) {
        listOf(
            Triple(Icons.Pdf, R.string.add_files, onFiles),
            Triple(Icons.Note, R.string.add_note, onNote),
        ).forEach { (icon, label, action) ->
            Row(
                Modifier.fillMaxWidth().clickable(role = Role.Button) { onDismiss(); action() }.heightIn(min = 64.dp).padding(horizontal = 24.dp, vertical = 8.dp),
                Arrangement.spacedBy(16.dp),
                Alignment.CenterVertically,
            ) {
                Icon(icon, null)
                Column {
                    Text(stringResource(label), style = MaterialTheme.typography.titleMedium)
                    if (label == R.string.add_files) Quiet(stringResource(R.string.add_files_about))
                }
            }
        }
        Quiet(stringResource(R.string.add_share_about), Modifier.padding(24.dp, 12.dp))
    }
}

@Composable
private fun Home(indexing: Indexing, onSearch: () -> Unit, onDocument: (Long) -> Unit, onFiles: () -> Unit, onNote: () -> Unit) {
    val database = indexing.database
    val state = load(changes = database.changes) { HomeState(database.library.recentlyAdded(5), database.jobs.list()) }
    val indexer by indexing.indexer.state.collectAsState()
    HomeScreen(state, indexer, onSearch, onDocument, onFiles, onNote)
}

@Composable
private fun LibraryTab(indexing: Indexing, onSearch: () -> Unit, onDocument: (Long) -> Unit, onFiles: () -> Unit, onNote: () -> Unit) {
    val database = indexing.database
    val scope = rememberCoroutineScope()
    var filter by rememberSaveable { mutableStateOf(KindFilter.ALL) }
    val state = load(filter, changes = database.changes) {
        val documents = database.library.documents(filter.kinds)
        LibraryState(documents, database.jobs.list(), documents.isEmpty() && database.library.recentlyAdded(1).isEmpty())
    }
    val indexer by indexing.indexer.state.collectAsState()
    fun change(action: (Long) -> Unit): (IndexJob) -> Unit = { job ->
        scope.launch(Dispatchers.IO) {
            action(job.id)
            indexing.start()
        }
    }
    LibraryScreen(
        state, indexer, filter, { filter = it }, onSearch, onDocument,
        onRetry = change(database.jobs::retry), onRemove = change(database.jobs::remove), onFiles, onNote,
    )
}

@Composable
private fun Search(indexing: Indexing, onBack: () -> Unit, onOpen: (Route) -> Unit) {
    val database = indexing.database
    var question by rememberSaveable { mutableStateOf("") }
    var kind by rememberSaveable { mutableStateOf(KindFilter.ALL) }
    var time by rememberSaveable { mutableStateOf(TimeFilter.ANY) }
    val results = load(question, kind, time, changes = database.changes) {
        if (question.isBlank()) return@load null
        delay(200) // Not after every letter of a fast typist.
        val from = time.days?.let { System.currentTimeMillis() - TimeUnit.DAYS.toMillis(it.toLong()) }
        val hits = indexing.answers.find(question, SearchFilter(from, kinds = kind.kinds))
        val marks = database.search.matches(question, hits)
        SearchResults(
            question.trim(),
            hits.map { hit ->
                val found = marks[hit.chunkId].orEmpty()
                val page = database.library.pageAt(hit.documentId, hit.start + bestSentence(hit.text, found).first)
                FoundPassage(hit, found, page, database.library.pageState(hit.documentId, page) == "RECOGNIZED")
            },
            libraryEmpty = hits.isEmpty() && database.library.recentlyAdded(1).isEmpty(),
        )
    }
    val answers = answers(indexing, (results as? Load.Ready)?.value)
    SearchScreen(
        question, { question = it.take(1_000) }, results, kind, { kind = it }, time, { time = it }, onBack, answers,
        onAnswer = { (answer, _) ->
            val place = answer.place
            onOpen(Route(Screen.DOCUMENT, answer.hit.documentId, answer.hit.chunkId, question, place?.first ?: 0, place?.let { it.last + 1 } ?: 0))
        },
        onPassage = { onOpen(Route(Screen.DOCUMENT, it.documentId, it.chunkId, question)) },
    )
}

/** The passages are shown first. Reading them for an answer takes longer, and begins when nobody types anymore. */
@Composable
private fun answers(indexing: Indexing, results: SearchResults?): AnswerState {
    val question = results?.question.orEmpty()
    val read = results?.hits.orEmpty().take(Answers.PASSAGES).map { it.hit }
    // The same question with the same passages has the same answer.
    val state by key(question, read) {
        produceState<AnswerState>(AnswerState.None) {
            if (read.isEmpty() || !Answers.isQuestion(question)) return@produceState
            if (withContext(Dispatchers.IO) { indexing.models.active() } == null) return@produceState
            value = AnswerState.Looking
            delay(400)
            val found = indexing.answers.answer(question, read)
            value = if (found.isEmpty()) AnswerState.NotFound else AnswerState.Found(
                withContext(Dispatchers.IO) {
                    val library = indexing.database.library
                    found.map {
                        val page = library.pageAt(it.hit.documentId, it.place?.first ?: it.hit.start)
                        ShownAnswer(it, page, library.pageState(it.hit.documentId, page) == "RECOGNIZED")
                    }
                },
            )
        }
    }
    return state
}

private const val BEST_PLACES = 10

private fun document(indexing: Indexing, route: Route): DocumentState? {
    val database = indexing.database
    val info = database.library.document(route.documentId) ?: return null
    val pages = database.library.pages(route.documentId)
    val shown = if (info.kind == DocumentKind.PDF) pages.map { it.copy(text = joinPrintedLines(it.text)) } else pages
    val hits = if (route.question.isBlank()) emptyList()
    else {
        // Only the best places, because almost every passage has some word of a long question. The opened one is always there.
        val found = database.search.find(route.question, filter = SearchFilter(documentId = route.documentId), limit = 30)
        val best = found.take(maxOf(BEST_PLACES, found.indexOfFirst { it.chunkId == route.chunkId } + 1))
        // A passage that was found by its meaning may share no word with the question.
        val opened = if (best.any { it.chunkId == route.chunkId }) null else database.search.passage(route.chunkId)
        (best + listOfNotNull(opened)).sortedBy { it.start }
    }
    val marks = database.search.matches(route.question, hits)
    val sentences = hits.map { hit ->
        val words = marks[hit.chunkId].orEmpty()
        // Without a matching word nothing says which sentence it is, so the whole passage is marked.
        val sentence = if (words.isEmpty()) hit.text.indices else bestSentence(hit.text, words)
        if (hit.chunkId == route.chunkId && route.to > 0) route.from until route.to
        else hit.start + sentence.first..hit.start + sentence.last
    }
    return DocumentState(
        info, partsOf(shown), sentences,
        firstMatch = hits.indexOfFirst { it.chunkId == route.chunkId }.coerceAtLeast(0),
        incomplete = pages.any { it.state == "INCOMPLETE" },
        turns = if (info.kind == DocumentKind.PDF && indexing.readsPictures) database.jobs.turns(database.library.originalFile(info.id).name) else null,
    )
}

private fun settings(context: Context, indexing: Indexing, models: Models): SettingsState {
    val app = context.applicationInfo
    val libraries = File(app.nativeLibraryDir).listFiles().orEmpty().sumOf { it.length() }
    val version = context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty()
    return SettingsState(indexing.database.library.storage(), models.storedBytes(), File(app.sourceDir).length() + libraries, version, indexing.models.active() != null)
}
