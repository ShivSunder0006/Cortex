package dev.cortex.app

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.lifecycleScope
import dev.cortex.indexing.ImportResult
import dev.cortex.indexing.Indexing
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Takes what another app shares. It stays open while it copies, because the right to read a file ends with it. */
class ShareActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { CortexTheme { Surface { Text(stringResource(R.string.import_saving), Modifier.padding(24.dp)) } } }
        // After a rotation this starts again. What was saved before is recognised by its content.
        lifecycleScope.launch {
            val indexing = withContext(Dispatchers.IO) { Indexing.get(this@ShareActivity) }
            val files = files(intent)
            val text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString()
            val results = when {
                files.isNotEmpty() -> files.map { indexing.importer.file(it) }
                text != null -> listOf(indexing.importer.sharedText(text, intent.getStringExtra(Intent.EXTRA_SUBJECT)))
                else -> listOf(ImportResult.Empty)
            }
            indexing.start()
            Toast.makeText(applicationContext, results.message(this@ShareActivity), Toast.LENGTH_LONG).show()
            finish()
        }
    }

    @Suppress("DEPRECATION") // The new methods need Android 13.
    private fun files(intent: Intent): List<Uri> = when {
        intent.action == Intent.ACTION_SEND_MULTIPLE && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU ->
            intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java).orEmpty()
        intent.action == Intent.ACTION_SEND_MULTIPLE ->
            intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM).orEmpty()
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU ->
            listOfNotNull(intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java))
        else -> listOfNotNull(intent.getParcelableExtra(Intent.EXTRA_STREAM))
    }
}
