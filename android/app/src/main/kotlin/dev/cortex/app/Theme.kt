package dev.cortex.app

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The amber of the icon. It marks where something was found, and nothing else. */
val LocalMark = staticCompositionLocalOf { Color.Unspecified }

private fun colors(dark: Boolean, ground: Color, paper: Color, ink: Color, quiet: Color, line: Color, edge: Color, soft: Color, onInk: Color, error: Color) =
    (if (dark) darkColorScheme() else lightColorScheme()).copy(
        primary = ink, onPrimary = onInk, primaryContainer = soft, onPrimaryContainer = ink,
        secondary = ink, onSecondary = onInk, secondaryContainer = soft, onSecondaryContainer = ink,
        tertiary = ink, onTertiary = onInk, tertiaryContainer = soft, onTertiaryContainer = ink,
        background = ground, onBackground = ink, surface = ground, onSurface = ink,
        surfaceVariant = soft, onSurfaceVariant = quiet, surfaceTint = ink,
        surfaceContainerLowest = paper, surfaceContainerLow = paper, surfaceContainer = paper,
        surfaceContainerHigh = paper, surfaceContainerHighest = soft,
        inverseSurface = ink, inverseOnSurface = onInk, inversePrimary = onInk,
        outline = edge, outlineVariant = line, error = error, onError = onInk,
    )

internal val LightColors = colors(
    dark = false, ground = Color(0xFFF5F7F9), paper = Color.White, ink = Color(0xFF1F2A37), quiet = Color(0xFF55616F),
    line = Color(0xFFD9DFE5), edge = Color(0xFF7F8B98), soft = Color(0xFFE6EBF0), onInk = Color.White, error = Color(0xFFA3341F),
)

internal val DarkColors = colors(
    dark = true, ground = Color(0xFF12181F), paper = Color(0xFF1B242E), ink = Color(0xFFE8ECF0), quiet = Color(0xFFA7B2BE),
    line = Color(0xFF303C48), edge = Color(0xFF7C8996), soft = Color(0xFF28333F), onInk = Color(0xFF12181F), error = Color(0xFFFFB4A3),
)

internal val LightMark = Color(0xFFF9DB98)
internal val DarkMark = Color(0xFF665020)

private fun text(size: Int, line: Int, weight: FontWeight = FontWeight.Normal) =
    TextStyle(fontSize = size.sp, lineHeight = line.sp, fontWeight = weight)

private val Type = Typography(
    headlineLarge = text(32, 40, FontWeight.SemiBold), // Title of a main screen
    headlineSmall = text(24, 32, FontWeight.SemiBold),
    titleLarge = text(20, 28, FontWeight.SemiBold), // Part of a screen
    titleMedium = text(17, 24, FontWeight.Medium), // One line in a list
    titleSmall = text(14, 20, FontWeight.SemiBold),
    bodyLarge = text(17, 25),
    bodyMedium = text(16, 24),
    bodySmall = text(14, 20),
    labelLarge = text(16, 24, FontWeight.SemiBold), // Buttons
    labelMedium = text(13, 16, FontWeight.Medium), // Bar at the bottom
)

/** Text of a document. */
val Reading = text(18, 29)

private val Corners = Shapes(small = RoundedCornerShape(10.dp), medium = RoundedCornerShape(12.dp), large = RoundedCornerShape(16.dp))

@Composable
fun CortexTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    CompositionLocalProvider(LocalMark provides if (dark) DarkMark else LightMark) {
        MaterialTheme(if (dark) DarkColors else LightColors, shapes = Corners, typography = Type, content = content)
    }
}
