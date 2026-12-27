package dev.cortex.app

import android.os.Bundle
import android.os.Debug
import android.os.PowerManager
import android.util.Log
import android.view.WindowManager
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.lifecycle.lifecycleScope
import dev.cortex.llm.LlamaModel
import dev.cortex.llm.LlamaRuntime
import dev.cortex.llm.Pooling
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Runs one measurement and writes one JSON file. Driven by `scripts/bench_device.py` and
 * `cortex_ml/export/encoder_parity.py`. Runs in a visible activity because Android slows down
 * background work.
 *
 * Start each run in a fresh process: peak memory is counted per process.
 */
class HarnessActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val status = TextView(this).apply { text = "Measuring…"; setPadding(48, 160, 48, 48) }
        setContentView(status)

        val out = File(getExternalFilesDir("harness"), requireNotNull(intent.getStringExtra("out")))
        lifecycleScope.launch {
            val result = withContext(Dispatchers.Default) {
                runCatching {
                    LlamaRuntime.ensureLoaded(this@HarnessActivity, intent.getStringExtra("cpu"))
                    when (val mode = intent.getStringExtra("mode")) {
                        "generate" -> generate()
                        "embed" -> embed()
                        "encode" -> encode()
                        else -> error("Unknown mode $mode")
                    }
                }.getOrElse {
                    Log.e("CortexHarness", "Run failed", it)
                    JSONObject().put("error", it.toString())
                }
            }
            withContext(Dispatchers.IO) {
                // Renaming last means the script never reads a half-written file.
                val partial = File(out.path + ".partial")
                partial.writeText(result.toString())
                partial.renameTo(out)
            }
            status.text = "Done: ${out.name}"
        }
    }

    private fun generate(): JSONObject {
        val contextSize = intent.getIntExtra("ctx", 512)
        val promptTokens = intent.getIntExtra("prompt", 256)
        val newTokens = intent.getIntExtra("gen", 32)
        val threads = intent.getIntExtra("threads", LlamaRuntime.suggestedThreads)
        val mmap = intent.getBooleanExtra("mmap", true)
        val repack = intent.getBooleanExtra("repack", true)
        val quantizedCache = intent.getBooleanExtra("kvq8", false)
        val runs = intent.getIntExtra("runs", 3)
        require(promptTokens + newTokens <= contextSize) { "Prompt and answer do not fit in the context" }

        val thermalBefore = thermalStatus()
        val memoryBefore = memory()
        val (loadMs, model) = timed { LlamaModel.load(this, modelFile(), mmap, repack) }
        return model.use {
            val memoryLoaded = memory()
            val (contextMs, session) = timed {
                model.newTextSession(contextSize, threads, quantizedCache = quantizedCache)
            }
            session.use {
                val samples = JSONArray()
                val prompt = promptOf(model, promptTokens)
                repeat(runs) {
                    session.reset()
                    val (promptMs, _) = timed { check(session.read(prompt)) }
                    val (generateMs, _) = timed {
                        repeat(newTokens) {
                            // Keep going after an end-of-answer token, so every run does equal work.
                            check(session.read(intArrayOf(session.nextToken() ?: prompt.last())))
                        }
                    }
                    samples.put(
                        JSONObject()
                            .put("prompt_ms", promptMs)
                            .put("generate_ms", generateMs)
                            .put("prompt_tokens_per_s", promptTokens * 1000.0 / promptMs)
                            .put("generate_tokens_per_s", newTokens * 1000.0 / generateMs),
                    )
                }
                common(model)
                    .put("ctx", contextSize).put("prompt_tokens", promptTokens).put("new_tokens", newTokens)
                    .put("threads", threads).put("mmap", mmap).put("repack", repack).put("kv_q8", quantizedCache)
                    .put("load_ms", loadMs).put("context_ms", contextMs)
                    .put("runs", samples)
                    .put("memory_before", memoryBefore)
                    .put("memory_loaded", memoryLoaded)
                    .put("memory_end", memory())
                    .put("thermal_before", thermalBefore).put("thermal_after", thermalStatus())
            }
        }
    }

    /**
     * Each text is a string, or a list of tokens that are ready to use. With a `head` file, the answer model's
     * last layer is applied: one list per output, the weights first and then the constant.
     */
    private fun embed(): JSONObject {
        val head = intent.getStringExtra("head")?.let { file ->
            val rows = JSONArray(File(file).readText())
            List(rows.length()) { r -> rows.getJSONArray(r).let { row -> FloatArray(row.length()) { row.getDouble(it).toFloat() } } }
        }
        val texts = JSONArray(File(requireNotNull(intent.getStringExtra("texts"))).readText())
        val pooling = Pooling.valueOf(intent.getStringExtra("pooling") ?: "MODEL_DEFAULT")
        val threads = intent.getIntExtra("threads", LlamaRuntime.suggestedThreads)
        val maxTokens = intent.getIntExtra("ctx", 512)
        return LlamaModel.load(this, modelFile()).use { model ->
            model.newEncoderSession(maxTokens, threads, pooling).use { session ->
                val items = JSONArray()
                val (totalMs, _) = timed {
                    for (i in 0 until texts.length()) {
                        val tokens = when (val text = texts.get(i)) {
                            is JSONArray -> IntArray(text.length()) { text.getInt(it) }
                            else -> model.tokenize(text as String)
                        }
                        val raw = session.encode(tokens, unitLength = head == null)
                        val vector = if (head == null) raw else marks(raw, head)
                        items.put(
                            JSONObject()
                                .put("tokens", JSONArray(tokens))
                                .put("vector", JSONArray(vector.map(Float::toDouble))),
                        )
                    }
                }
                common(model).put("pooling", pooling.name).put("total_ms", totalMs)
                    .put("memory_end", memory()).put("items", items)
            }
        }
    }

    private fun marks(vectors: FloatArray, head: List<FloatArray>): FloatArray {
        val size = head[0].size - 1
        return FloatArray(vectors.size / size * head.size) { i ->
            val row = head[i % head.size]
            val start = i / head.size * size
            var sum = row[size]
            for (k in 0 until size) sum += row[k] * vectors[start + k]
            sum
        }
    }

    /** Speed of a search or answer model: reads a text of `tokens` pieces `runs` times. */
    private fun encode(): JSONObject {
        val tokens = intent.getIntExtra("tokens", 384)
        val pooling = Pooling.valueOf(intent.getStringExtra("pooling") ?: "MODEL_DEFAULT")
        val threads = intent.getIntExtra("threads", LlamaRuntime.suggestedThreads)
        val runs = intent.getIntExtra("runs", 10)
        val thermalBefore = thermalStatus()
        val memoryBefore = memory()
        val (loadMs, model) = timed { LlamaModel.load(this, modelFile()) }
        return model.use {
            val (contextMs, session) = timed { model.newEncoderSession(tokens, threads, pooling) }
            session.use {
                val text = promptOf(model, tokens)
                val (firstMs, _) = timed { session.encode(text) }
                val samples = JSONArray()
                repeat(runs) { samples.put(JSONObject().put("encode_ms", timed { session.encode(text) }.first)) }
                common(model)
                    .put("mode", "encode").put("tokens", tokens).put("pooling", pooling.name).put("threads", threads)
                    .put("load_ms", loadMs).put("context_ms", contextMs).put("first_ms", firstMs)
                    .put("runs", samples)
                    .put("memory_before", memoryBefore).put("memory_end", memory())
                    .put("thermal_before", thermalBefore).put("thermal_after", thermalStatus())
            }
        }
    }

    private fun common(model: LlamaModel): JSONObject {
        val device = DeviceFacts.read(this)
        return JSONObject()
            .put("model", modelFile().name)
            .put("model_description", model.info.description)
            .put("model_bytes", modelFile().length())
            .put("parameters", model.info.parameters)
            .put("vocabulary", model.info.vocabularySize)
            .put("cpu_features", LlamaRuntime.systemInfo())
            .put("device", device.name).put("chip", device.chip).put("android_api", device.androidApi)
            .put("total_ram_mb", device.totalRamMb).put("available_ram_mb_end", device.availableRamMb)
            .put("core_max_mhz", JSONArray(device.coreMaxMhz))
    }

    private fun modelFile() = File(requireNotNull(intent.getStringExtra("model")))

    private fun promptOf(model: LlamaModel, count: Int): IntArray {
        val once = model.tokenize(PASSAGE)
        return IntArray(count) { once[it % once.size] }
    }

    /** rss_anon is memory Android cannot take back. rss_file is mapped from the model file and can be dropped. */
    private fun memory(): JSONObject {
        val fields = File("/proc/self/status").readLines()
            .mapNotNull { line -> Regex("(VmHWM|VmRSS|RssAnon|RssFile):\\s+(\\d+) kB").find(line)?.destructured }
            .associate { (name, kb) -> name to kb.toLong() / 1024 }
        val pss = Debug.MemoryInfo().also(Debug::getMemoryInfo).totalPss / 1024
        return JSONObject()
            .put("peak_rss_mb", fields["VmHWM"]).put("rss_mb", fields["VmRSS"])
            .put("rss_anon_mb", fields["RssAnon"]).put("rss_file_mb", fields["RssFile"])
            .put("pss_mb", pss)
    }

    private fun thermalStatus(): Int =
        if (android.os.Build.VERSION.SDK_INT >= 29) getSystemService(PowerManager::class.java).currentThermalStatus else -1

    private inline fun <T> timed(block: () -> T): Pair<Double, T> {
        val start = System.nanoTime()
        val value = block()
        return (System.nanoTime() - start) / 1e6 to value
    }

    private companion object {
        const val PASSAGE =
            "Ceramic firing happens in stages. During bisque firing, water and organic matter leave the clay body. " +
                "During glaze firing, the coating melts and bonds to the surface. The cooling rate decides which " +
                "crystals form, how strong the piece becomes, and whether it cracks. Potters keep a written log of " +
                "every firing, because small changes in temperature, holding time and kiln position change the result. "
    }
}
