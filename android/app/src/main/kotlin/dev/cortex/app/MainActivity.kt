package dev.cortex.app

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
import dev.cortex.data.ChunkIndex
import dev.cortex.llm.LlamaModel
import dev.cortex.llm.LlamaRuntime
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/**
 * Phase 0 screen: shows that the three building blocks run on this phone. It is a test bench, not
 * the product design. The design system and real screens arrive in Phase 3.
 */
class MainActivity : ComponentActivity() {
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
        value = withContext(Dispatchers.IO) { runCatching(::checkSearch).getOrElse { "Failed: ${it.message}" } }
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

private fun checkSearch(): String = ChunkIndex.open(":memory:", 4).use { index ->
    index.add(1, "Kiln firing schedule", floatArrayOf(1f, 0f, 0f, 0f), capturedAt = 1)
    index.add(2, "Sourdough starter", floatArrayOf(0f, 1f, 0f, 0f), capturedAt = 2)
    val hit = index.search("kiln", floatArrayOf(1f, 0f, 0f, 0f)).first()
    check(hit.chunkId == 1L) { "Unexpected result: ${hit.text}" }
    "Keyword and vector search work. ${index.versions()}"
}
