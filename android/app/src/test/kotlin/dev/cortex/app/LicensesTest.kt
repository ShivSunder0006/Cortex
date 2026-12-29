package dev.cortex.app

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

class LicensesTest {
    @Test
    fun `no word of a license is lost or changed`() {
        val files = File("src/main/assets/licenses").listFiles { file -> file.extension == "txt" }.orEmpty()
        assertEquals(10, files.size)
        for (file in files) {
            val words = { text: String -> text.split(Regex("\\s+")).filter { word -> word.isNotEmpty() && !word.all { it == '=' || it == '-' } } }
            assertEquals(file.name, words(file.readText()), words(licenseParagraphs(file.readText()).joinToString("\n")))
        }
    }
}
