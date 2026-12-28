package dev.cortex.indexing

import android.content.Context
import dev.cortex.llm.LlamaModel
import java.io.File

/** Counts the word pieces of a text, with the list from the APK, see `docs/adr/0011-word-list-in-the-apk.md`. */
internal class WordList(private val context: Context) {
    private val words: LlamaModel by lazy {
        // llama.cpp needs a real file. Written anew at each start, because an update of the app may bring another list.
        val file = File(context.noBackupFilesDir, NAME)
        val partial = File(context.noBackupFilesDir, "$NAME.new") // Always the same name, so a stopped start leaves nothing behind.
        try {
            context.assets.open(NAME).use { input -> partial.outputStream().use(input::copyTo) }
            check(partial.renameTo(file)) { "Could not save the word list" }
        } finally {
            partial.delete()
        }
        LlamaModel.loadWords(context, file)
    }

    fun count(text: String): Int = words.tokenize(text, addSpecial = false).size

    private companion object {
        const val NAME = "core-words.gguf"
    }
}
