package dev.cortex.app

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.unit.dp

/** Drawn for this app, because an icon library would cost more space than all of them. */
object Icons {
    val Search = icon("search", "M4.5 11a6.5 6.5 0 1 0 13 0a6.5 6.5 0 1 0 -13 0M16 16l4.5 4.5")
    val Back = icon("back", "M19 12H5M11 6l-6 6 6 6", mirrored = true)
    val Pdf = icon("pdf", "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6")
    val Text = icon("text", "M5 6h14M5 10h14M5 14h14M5 18h8")
    val Note = icon("note", "M4 20l1-4L16 5l3 3L8 19zM14 7l3 3")
    val Web = icon("web", "M3.5 12a8.5 8.5 0 1 0 17 0a8.5 8.5 0 1 0 -17 0M3.5 12h17M12 3.5c5 5 5 12 0 17c-5-5-5-12 0-17")
    val Home = icon("home", "M4 11l8-7 8 7v9h-5v-6H9v6H4z")
    val Library = icon("library", "M5 4v16M10 4v16M14.5 5l4.5 15")
    val Settings = icon("settings", "M4 7h9M17 7h3M4 17h3M11 17h9M13 7a2 2 0 1 0 4 0a2 2 0 1 0 -4 0M7 17a2 2 0 1 0 4 0a2 2 0 1 0 -4 0")
    val Add = icon("add", "M12 5v14M5 12h14")
    val Close = icon("close", "M6 6l12 12M18 6L6 18")
    val Up = icon("up", "M6 15l6-6 6 6")
    val Down = icon("down", "M6 9l6 6 6-6")
    val More = icon("more", "M12 5.5v.01M12 12v.01M12 18.5v.01", width = 2.5f)

    private fun icon(name: String, path: String, width: Float = 1.75f, mirrored: Boolean = false): ImageVector =
        ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f, autoMirror = mirrored).addPath(
            addPathNodes(path),
            stroke = SolidColor(Color.Black),
            strokeLineWidth = width,
            strokeLineCap = StrokeCap.Round,
            strokeLineJoin = StrokeJoin.Round,
        ).build()
}
