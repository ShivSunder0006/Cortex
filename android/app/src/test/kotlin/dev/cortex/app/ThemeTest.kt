package dev.cortex.app

import androidx.compose.material3.ColorScheme
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import org.junit.Assert.assertTrue
import org.junit.Test

class ThemeTest {
    private fun contrast(a: Color, b: Color): Float {
        val (dark, light) = listOf(a.luminance(), b.luminance()).sorted()
        return (light + 0.05f) / (dark + 0.05f)
    }

    /** WCAG AA: 4.5 for text, 3 for the edge of a field. */
    @Test
    fun `text can be read on every ground it is used on`() {
        for ((name, colors, mark) in listOf<Triple<String, ColorScheme, Color>>(Triple("light", LightColors, LightMark), Triple("dark", DarkColors, DarkMark))) {
            fun check(what: String, front: Color, ground: Color, least: Float = 4.5f) =
                contrast(front, ground).let { assertTrue("$name, $what: $it", it >= least) }
            for (ground in listOf(colors.background, colors.surfaceContainer, colors.surfaceVariant)) {
                check("text", colors.onSurface, ground)
                check("quiet text", colors.onSurfaceVariant, ground)
            }
            check("error", colors.error, colors.background)
            check("error in a dialog", colors.error, colors.surfaceContainerHigh)
            check("button", colors.onPrimary, colors.primary)
            check("message", colors.inverseOnSurface, colors.inverseSurface)
            check("mark", colors.onSurface, mark)
            check("edge of a field", colors.outline, colors.surfaceContainer, 3f)
            check("edge of a field", colors.outline, colors.background, 3f)
        }
    }
}
