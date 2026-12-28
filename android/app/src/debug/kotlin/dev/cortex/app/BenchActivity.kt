package dev.cortex.app

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import dev.cortex.data.CortexDatabase
import dev.cortex.data.DocumentKind
import dev.cortex.data.NewDocument
import dev.cortex.data.Page
import dev.cortex.llm.LlamaModel
import dev.cortex.llm.LlamaRuntime
import dev.cortex.parser.DocumentParser
import dev.cortex.parser.FileKind
import dev.cortex.parser.ParseResult
import dev.cortex.retrieval.Chunk
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** Test bench: shows that the building blocks run on this phone. Only in debug builds, start it with adb. */
class BenchActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            MaterialTheme(if (isSystemInDarkTheme()) darkColorScheme() else lightColorScheme()) {
                Surface(Modifier.fillMaxSize()) { FeasibilityScreen() }
            }
        }
    }
}

@Composable
private fun FeasibilityScreen() {
    val context = LocalContext.current
    val device = remember { DeviceFacts.read(context) }
    val search by produceState("Checking…") {
        value = withContext(Dispatchers.IO) { runCatching { checkSearch(context.cacheDir) }.getOrElse { "Failed: ${it.message}" } }
    }
    val reading by produceState("Checking…") {
        value = runCatching { checkReading(context) }.getOrElse { "Failed: ${it.message}" }
    }
    Column(
        Modifier.safeDrawingPadding().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(24.dp),
    ) {
        Text("Cortex feasibility check", style = MaterialTheme.typography.headlineSmall)
        Section("This phone") {
            Text("${device.name}, ${device.chip}, Android API ${device.androidApi}")
            Text("${device.availableRamMb} MB free of ${device.totalRamMb} MB RAM")
            Text(device.abis.joinToString())
        }
        Section("Search index") { Text(search) }
        Section("Reading files") { Text(reading) }
        Section("Language model") { ModelTrial(File(context.getExternalFilesDir(null), "models")) }
    }
}

@Composable
private fun Section(title: String, content: @Composable () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium)
        content()
    }
}

@Composable
private fun ModelTrial(folder: File) {
    val context = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()
    val model = remember { folder.listFiles { file -> file.extension == "gguf" }?.minByOrNull(File::length) }
    var prompt by remember { mutableStateOf("The three stages of firing ceramics are") }
    var answer by remember { mutableStateOf("") }
    var running by remember { mutableStateOf(false) }

    if (model == null) {
        Text("No model file found. Copy a .gguf file to:\n$folder")
        return
    }
    Text("${model.name}, ${model.length() / 1_000_000} MB")
    OutlinedTextField(prompt, { prompt = it }, Modifier.fillMaxWidth(), label = { Text("Text to continue") })
    Button(
        enabled = !running && prompt.isNotBlank(),
        onClick = {
            running = true
            answer = ""
            scope.launch {
                try {
                    withContext(Dispatchers.Default) {
                        LlamaModel.load(context, model).use { llm ->
                            llm.newTextSession(contextSize = 512, threads = LlamaRuntime.suggestedThreads).use { session ->
                                session.generate(llm.tokenize(prompt), maxNewTokens = 64).collect { answer += it }
                            }
                        }
                    }
                } catch (e: IllegalStateException) {
                    answer = "Failed: ${e.message}"
                } finally {
                    running = false
                }
            }
        },
    ) { Text(if (running) "Generating…" else "Generate") }
    if (answer.isNotEmpty()) Text(answer)
}

private fun checkSearch(folder: File): String {
    val file = File(folder, "check.db")
    SQLiteDatabase.deleteDatabase(file)
    return CortexDatabase.open(file).use { database ->
        val space = database.library.vectorSpace("check", 4)
        listOf("Kiln firing schedule", "Sourdough starter").forEachIndexed { i, text ->
            val document = NewDocument("", DocumentKind.NOTE, capturedAt = 0, contentHash = text, listOf(Page(text)))
            database.library.add(document, listOf(Chunk(0, text.length, text, heading = "")))
            database.library.addVectors(space, mapOf(i + 1L to FloatArray(4) { if (it == i) 1f else 0f }))
        }
        val hit = database.search.find("kiln", space, floatArrayOf(1f, 0f, 0f, 0f)).first()
        check(hit.chunkId == 1L) { "Unexpected result: ${hit.text}" }
        "Keyword and vector search work. ${database.versions()}"
    }
}

/** PdfBox repairs the missing table of contents of this file, so it also shows that repairing works. */
private suspend fun checkReading(context: Context): String {
    val pdf = """
        %PDF-1.4
        1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
        2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj
        3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Contents 4 0 R
            /Resources << /Font << /F 5 0 R >> >> >> endobj
        4 0 obj << /Length 41 >> stream
        BT /F 12 Tf 20 200 Td (Kiln notes) Tj ET
        endstream endobj
        5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj
        trailer << /Root 1 0 R >>
    """.trimIndent()
    val file = File(context.cacheDir, "check.pdf")
    withContext(Dispatchers.IO) { file.writeText(pdf) }
    val result = DocumentParser(context).parse(file, FileKind.PDF)
    val text = (result as? ParseResult.Success)?.pages?.singleOrNull()?.text
    check(text == "Kiln notes") { "Unexpected result: $result" }
    return "PDF files can be read, in a process without permissions."
}
