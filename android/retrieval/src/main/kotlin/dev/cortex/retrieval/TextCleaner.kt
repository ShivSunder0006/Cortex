package dev.cortex.retrieval

import java.text.Normalizer

/** Port of `clean` in `cortex_ml/retrieval/text.py`. Golden files compare both. */
object TextCleaner {
    /** Joins split accents, removes invisible characters, and tidies spaces and blank lines. Keeps indentation. */
    fun clean(text: String): String {
        val joined = Normalizer.normalize(text.replace("\r\n", "\n").replace('\r', '\n'), Normalizer.Form.NFC)
        val kept = buildString(joined.length) { joined.forEach { if (!isDropped(it)) append(it) } }
        val out = StringBuilder(kept.length)
        var newlines = 0
        for (line in kept.split('\n')) {
            val tidy = tidy(line)
            if (tidy.isNotEmpty()) {
                // At most one blank line, and none at the start.
                if (out.isNotEmpty()) repeat(minOf(newlines, 2)) { out.append('\n') }
                out.append(tidy)
                newlines = 0
            }
            newlines++
        }
        return out.toString()
    }

    private fun tidy(line: String): String {
        val body = line.indexOfFirst { it != ' ' && it != '\t' }
        if (body < 0) return ""
        val out = StringBuilder(line.length)
        for (i in 0 until body) out.append(if (line[i] == '\t') "    " else " ")
        var inSpaces = false
        for (i in body until line.length) {
            val space = isJoinedSpace(line[i])
            if (!space) out.append(line[i]) else if (!inSpaces) out.append(' ')
            inSpaces = space
        }
        var end = out.length
        while (end > 0 && Characters.isSpace(out[end - 1].code)) end--
        return out.substring(0, end)
    }

    private fun isJoinedSpace(c: Char): Boolean = when (c.code) {
        0x20, 0x09, 0xA0, 0x1680, in 0x2000..0x200A, 0x202F, 0x205F, 0x3000 -> true
        else -> false
    }

    private fun isDropped(c: Char): Boolean = when (c.code) {
        in 0x00..0x08, in 0x0B..0x1F, 0x7F, 0xAD, 0x200B, 0x2060, 0xFEFF -> true
        else -> false
    }
}
