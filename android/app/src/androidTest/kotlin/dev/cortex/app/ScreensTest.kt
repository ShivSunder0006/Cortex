package dev.cortex.app

import android.graphics.Bitmap
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.style.TextOverflow
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.cortex.core.Answer
import dev.cortex.data.*
import dev.cortex.indexing.IndexerState
import dev.cortex.indexing.PauseReason
import dev.cortex.packs.*
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** Shows each screen in each of its states, without a database, and checks what can be checked without looking. */
@RunWith(AndroidJUnit4::class)
class ScreensTest {
    @get:Rule
    val rule = createComposeRule()

    private val assets = InstrumentationRegistry.getInstrumentation().targetContext.assets
    private val day = 1_765_500_000_000L
    private val long = "A very long title that does not fit on one line, as papers and scanned manuals often have, with a file number 2024-1107-b"
    private val documents = listOf(
        DocumentInfo(1, "Kiln operating manual", DocumentKind.PDF, day, 48, 3),
        DocumentInfo(2, "Glaze test, copper on stoneware", DocumentKind.NOTE, day, 1, 0),
        DocumentInfo(3, long, DocumentKind.WEB, day, 1, 0),
        DocumentInfo(4, "", DocumentKind.TEXT, day, 1, 0),
    )
    private val jobs = listOf(
        IndexJob(1, "Studio handbook", DocumentKind.PDF, day, "a", 1, null),
        IndexJob(2, "Clay body data sheet", DocumentKind.PDF, day, "b", 0, null),
        IndexJob(3, "Supplier invoice", DocumentKind.PDF, day, "c", 1, "LOCKED"),
        IndexJob(4, "Old scan", DocumentKind.PDF, day, "d", 5, "CRASHED"),
    )
    private val working = IndexerState.Working(1, "Studio handbook", 112)
    private val passage = "Leave a finger's width between the pots. For stoneware glazes, fire to 1,240 °C and hold for 15 minutes before cooling. " +
        "Earthenware glazes need less heat, see the table on the next page."
    private fun hit(id: Long, kind: DocumentKind, title: String) = SearchHit(id, id, title, kind, day, 31, 0, "", passage, 1.0)
    private val marks = listOf("stoneware", "glazes", "fire").map { word -> passage.indexOf(word).let { it until it + word.length } }
    private val results = SearchResults(
        "stoneware glaze fire", listOf(FoundPassage(hit(1, DocumentKind.PDF, "Kiln operating manual"), marks, 31, fromPicture = true), FoundPassage(hit(2, DocumentKind.NOTE, long), marks, 1)), false,
    )
    private val pages = listOf(Page("Glaze firing\n\nLoad the kiln only when all glazes are dry.\n\n$passage\n\n"), Page("", state = "SCAN"), Page("Cone 6 is 1222 degrees.\n\n", "ppocrv5-mobile", "RECOGNIZED"), Page("Keep the lid closed.\n\n".repeat(30)))
    private val sentence = pages[0].text.indexOf("For stoneware").let { it until pages[0].text.indexOf(" Earthenware") }
    private val document = DocumentState(documents[0].copy(pages = 4), partsOf(pages), listOf(sentence, sentence), 0, incomplete = true, turns = mapOf(3 to PageTurn(2, waiting = true)))

    private val home: @Composable (Load<HomeState>, IndexerState) -> Unit = { state, indexer -> HomeScreen(state, indexer, {}, {}, {}, {}) }
    private val library: @Composable (Load<LibraryState>, IndexerState, KindFilter) -> Unit =
        { state, indexer, filter -> LibraryScreen(state, indexer, filter, {}, {}, {}, {}, {}, {}, {}) }
    private val search: @Composable (String, Load<SearchResults?>) -> Unit = { question, state -> search(question, state, AnswerState.None) }

    @Composable
    private fun search(question: String, state: Load<SearchResults?>, answers: AnswerState) =
        SearchScreen(question, {}, state, KindFilter.ALL, {}, TimeFilter.ANY, {}, {}, answers, {}, {})

    private val answer = ShownAnswer(Answer("1,240 °C", hit(1, DocumentKind.PDF, "Kiln operating manual"), 0..7), 31, fromPicture = true)
    private val older = ShownAnswer(Answer("about 1,220 °C, measured with the old cone in the middle of the kiln", hit(2, DocumentKind.NOTE, long), null), 1)

    private val pack = Pack(
        "core", 1, "Granite Embedding: Apache-2.0. Ettin: MIT.", "granite", 384, 1, 1, 2500, listOf(PackFile("search", "a", 39_263_000, "a".repeat(64))), "",
    )
    private val installed = InstalledPack(pack, emptyMap(), 820)
    private val core = PackView("core", pack, null, waiting = false, failure = null, fit = Fit.GOOD)
    private val readerPack = Pack("reader", 1, "PP-OCRv5: Apache-2.0", "", 0, 0, 1, 5000, listOf(PackFile("lines", "b", 10_253_000, "b".repeat(64))), "")
    private val reader = PackView("reader", readerPack, null, waiting = false, failure = null, fit = Fit.LITTLE_MEMORY)
    private val models: @Composable (ModelsState?, PackWork, Models.Busy?) -> Unit =
        { state, work, busy -> ModelsScreen(state?.let { Load.Ready(it) } ?: Load.Loading, work, busy, {}, {}, {}, {}, {}, {}) }

    @Composable
    private fun models(state: ModelsState?, work: PackWork = PackWork.Idle, busy: Models.Busy? = null) = models.invoke(state, work, busy)

    private val screens: Map<String, @Composable () -> Unit> = mapOf(
        "home" to { home(Load.Ready(HomeState(documents, jobs)), working) },
        "home-empty" to { home(Load.Ready(HomeState(emptyList(), emptyList())), IndexerState.Idle) },
        "home-loading" to { home(Load.Loading, IndexerState.Idle) },
        "home-error" to { home(Load.Failed {}, IndexerState.Idle) },
        "library" to { library(Load.Ready(LibraryState(documents, jobs, false)), working, KindFilter.ALL) },
        "library-paused" to { library(Load.Ready(LibraryState(documents, jobs, false)), IndexerState.Paused(PauseReason.BATTERY), KindFilter.PDF) },
        "library-filter-empty" to { library(Load.Ready(LibraryState(emptyList(), emptyList(), false)), IndexerState.Idle, KindFilter.WEB) },
        "library-empty" to { library(Load.Ready(LibraryState(emptyList(), emptyList(), true)), IndexerState.Idle, KindFilter.ALL) },
        "library-loading" to { library(Load.Loading, IndexerState.Idle, KindFilter.ALL) },
        "library-error" to { library(Load.Failed {}, IndexerState.Idle, KindFilter.ALL) },
        "search" to { search("stoneware glaze fire", Load.Ready(results)) },
        "search-answer" to { search("How hot is the glaze firing?", Load.Ready(results), AnswerState.Found(listOf(answer))) },
        "search-two-answers" to { search("How hot is the glaze firing?", Load.Ready(results), AnswerState.Found(listOf(answer, older))) },
        "search-looking" to { search("How hot is the glaze firing?", Load.Ready(results), AnswerState.Looking) },
        "search-no-answer" to { search("How hot is the glaze firing?", Load.Ready(results), AnswerState.NotFound) },
        "home-preparing" to { home(Load.Ready(HomeState(documents, emptyList())), IndexerState.Preparing(312)) },
        "search-start" to { search("", Load.Ready(null)) },
        "search-nothing" to { search("granite", Load.Ready(SearchResults("granite", emptyList(), false))) },
        "search-library-empty" to { search("granite", Load.Ready(SearchResults("granite", emptyList(), true))) },
        "search-loading" to { search("granite", Load.Loading) },
        "search-error" to { search("granite", Load.Failed {}) },
        "document" to { DocumentScreen(Load.Ready(document), {}, {}) },
        "document-empty" to { DocumentScreen(Load.Ready(document.copy(parts = emptyList(), matches = emptyList())), {}, {}) },
        "document-gone" to { DocumentScreen(Load.Ready(null), {}, {}) },
        "document-loading" to { DocumentScreen(Load.Loading, {}, {}) },
        "document-error" to { DocumentScreen(Load.Failed {}, {}, {}) },
        "note" to { NoteScreen({}, {}) },
        "settings" to { SettingsScreen(Load.Ready(SettingsState(StorageUse(81_000_000, 5_300_000), 39_263_000, 21_000_000, "0.1.0", byMeaning = true)), {}, {}) },
        "settings-loading" to { SettingsScreen(Load.Loading, {}, {}) },
        "settings-error" to { SettingsScreen(Load.Failed {}, {}, {}) },
        "licenses" to { LicensesScreen(Load.Ready(components(assets)), {}, {}) },
        "licenses-loading" to { LicensesScreen(Load.Loading, {}, {}) },
        "licenses-error" to { LicensesScreen(Load.Failed {}, {}, {}) },
        "license" to { LicenseScreen("PDFBox for Android", Load.Ready(licenseText(assets, "pdfbox.txt")), {}) },
        "license-loading" to { LicenseScreen("PDFBox for Android", Load.Loading, {}) },
        "license-error" to { LicenseScreen("PDFBox for Android", Load.Failed {}, {}) },
        "models" to { models(ModelsState(listOf(core), true, true)) },
        "models-start" to { models(ModelsState(emptyList(), true, true)) },
        "models-none" to { models(ModelsState(emptyList(), false, false)) },
        "models-looking" to { models(ModelsState(emptyList(), true, true), busy = Models.Busy.LIST) },
        "models-importing" to { models(ModelsState(listOf(core), true, true), PackWork.Importing) },
        "models-little-memory" to { models(ModelsState(listOf(core.copy(fit = Fit.LITTLE_MEMORY)), true, true)) },
        "models-no-space" to { models(ModelsState(listOf(core.copy(fit = Fit.NO_SPACE)), true, true)) },
        "models-downloading" to { models(ModelsState(listOf(core.copy(waiting = true)), true, true), PackWork.Downloading("core", 17_000_000, pack.bytes)) },
        "models-checking" to { models(ModelsState(listOf(core.copy(waiting = true)), true, true), PackWork.Checking("core")) },
        "models-wifi" to { models(ModelsState(listOf(core.copy(waiting = true)), true, true), PackWork.Waiting("core", WaitReason.WIFI)) },
        "models-installed" to { models(ModelsState(listOf(core.copy(installed = installed)), true, true)) },
        "models-update-failed" to {
            models(ModelsState(listOf(core.copy(offered = pack.copy(version = 2), installed = installed, failure = PackFailure.WRONG_CONTENT)), true, true))
        },
        "models-reader" to { models(ModelsState(listOf(core.copy(installed = installed), reader), true, true)) },
        "models-reader-installed" to { models(ModelsState(listOf(reader.copy(installed = InstalledPack(readerPack, emptyMap(), 1_300))), true, true)) },
        "models-loading" to { models(null) },
    )

    private fun checkAll(dark: Boolean, scale: Float) {
        val folder = File(InstrumentationRegistry.getInstrumentation().targetContext.getExternalFilesDir(null), "screens").apply { mkdirs() }
        var name by mutableStateOf(screens.keys.first())
        rule.setContent {
            DeviceConfigurationOverride(DeviceConfigurationOverride.FontScale(scale)) {
                CortexTheme(dark) { Surface(Modifier.fillMaxSize()) { key(name) { screens.getValue(name)() } } }
            }
        }
        // The circle of a loading screen never rests.
        rule.mainClock.autoAdvance = false
        val problems = mutableListOf<String>()
        for (screen in screens.keys) {
            name = screen
            rule.mainClock.advanceTimeBy(1_000)
            problems += problems().map { "$screen: $it" }
            val picture = rule.onRoot().captureToImage().asAndroidBitmap()
            File(folder, "$screen-${if (dark) "dark" else "light"}-$scale.png").outputStream().use { picture.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
        assertEquals("", problems.joinToString("\n"))
    }

    private fun problems(): List<String> = buildList {
        val least = with(rule.density) { 48f * density - 1 }
        val screen = rule.onRoot().fetchSemanticsNode().size
        for (node in rule.onAllNodes(hasClickAction()).fetchSemanticsNodes()) {
            val label = label(node)
            if (label.isBlank()) add("a button without a name at ${node.boundsInRoot}")
            val size = node.touchBoundsInRoot
            if (size.isEmpty) continue // Scrolled out of sight.
            // At the edge of the screen only a part is visible.
            val cut = size.bottom >= screen.height - 1 || size.right >= screen.width - 1
            if (!cut && (size.width < least || size.height < least)) add("'$label' is only ${size.width} x ${size.height} pixels")
        }
        for (node in rule.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsActions.GetTextLayoutResult), useUnmergedTree = true).fetchSemanticsNodes()) {
            val layouts = mutableListOf<TextLayoutResult>()
            node.config[SemanticsActions.GetTextLayoutResult].action?.invoke(layouts)
            val layout = layouts.firstOrNull() ?: continue
            // Not hasVisualOverflow: it also reports a fraction of a pixel.
            val lines = layout.multiParagraph
            val widest = (0 until lines.lineCount).maxOfOrNull { lines.getLineRight(it) - lines.getLineLeft(it) } ?: 0f
            val cut = lines.height > layout.size.height + 1 || widest > layout.size.width + 1 || lines.didExceedMaxLines
            if (cut && layout.layoutInput.overflow != TextOverflow.Ellipsis) {
                add("cut off: ${layout.layoutInput.text.take(60)}, $widest x ${lines.height} in ${layout.size}")
            }
        }
    }

    private fun label(node: SemanticsNode): String = (
        node.config.getOrNull(SemanticsProperties.ContentDescription).orEmpty() +
            node.config.getOrNull(SemanticsProperties.Text).orEmpty().map { it.text } +
            listOfNotNull(node.config.getOrNull(SemanticsProperties.EditableText)?.text) +
            if (node.config.contains(SemanticsActions.SetText)) listOf("field") else emptyList()
        ).joinToString(" ")

    @Test
    fun theHeaderShowsThePageThatIsVisible() {
        val last = pages.sumOf { it.text.length } - 30
        rule.setContent { CortexTheme { DocumentScreen(Load.Ready(document.copy(matches = listOf(sentence, last..last + 5))), {}, {}) } }
        rule.onNodeWithText("Page 1 of 4").assertIsDisplayed()
        rule.onNodeWithContentDescription("Next match").performClick()
        rule.onNodeWithText("Page 4 of 4").assertIsDisplayed()
        rule.onNodeWithText("Match 2 of 2").assertIsDisplayed()
        rule.onNodeWithContentDescription("Next match").performClick()
        rule.onNodeWithText("Page 1 of 4").assertIsDisplayed()
    }

    @Test
    fun aPageIsTurned() {
        val turned = mutableListOf<Pair<Int, Int>>()
        val scans = document.copy(parts = partsOf(pages.subList(1, 3)), matches = emptyList(), turns = emptyMap())
        rule.setContent { CortexTheme { DocumentScreen(Load.Ready(scans), {}, {}) { page, quarters -> turned += page to quarters } } }
        val buttons = rule.onAllNodesWithText("Wrong way up? Turn this page")
        buttons.assertCountEquals(2)
        buttons[1].performClick()
        rule.onNodeWithText("Where is the top of page 2?").assertIsDisplayed()
        rule.onNodeWithText("Let Cortex find out").assertIsSelected()
        rule.onNodeWithText("On the left").performClick()
        rule.onNodeWithText("Read again").performClick()
        assertEquals(listOf(2 to 1), turned)
        rule.onNodeWithText("Read again").assertDoesNotExist()
    }

    @Test fun light() = checkAll(dark = false, scale = 1f)
    @Test fun dark() = checkAll(dark = true, scale = 1f)
    @Test fun lightWithLargeText() = checkAll(dark = false, scale = 2f)
    @Test fun darkWithLargeText() = checkAll(dark = true, scale = 2f)
}
