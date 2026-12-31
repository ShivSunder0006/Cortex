package dev.cortex.retrieval

/**
 * Character rules of the Python reference. Regular expressions are avoided on purpose: `\s`, `\w` and `\d` mean
 * different things in Python, on Android and in the Java used for unit tests.
 */
internal object Characters {
    fun isSpace(c: Int): Boolean = when (c) {
        in 0x09..0x0D, in 0x1C..0x20, 0x85, 0xA0, 0x1680, in 0x2000..0x200A, 0x2028, 0x2029, 0x202F, 0x205F, 0x3000 -> true
        else -> false
    }

    /** Python's `\w`: letters, numbers and `_`. Vowel signs and accents are not included. */
    fun isWord(c: Int): Boolean = c == '_'.code || isLetter(c) || isNumber(c)

    fun isLetter(c: Int): Boolean = Character.isLetter(c)

    /** Python's `\d`: decimal digits of any script. */
    fun isDecimal(c: Int): Boolean = Character.getType(c) == Character.DECIMAL_DIGIT_NUMBER.toInt()

    /** Not `isLowerCase`: Android and desktop Java disagree about it. U+0295 is no longer lowercase on Android 17. */
    fun isLower(c: Int): Boolean = c == 0x295 || Character.getType(c) == Character.LOWERCASE_LETTER.toInt()

    private fun isNumber(c: Int): Boolean = when (Character.getType(c)) {
        Character.DECIMAL_DIGIT_NUMBER.toInt(), Character.LETTER_NUMBER.toInt(), Character.OTHER_NUMBER.toInt() -> true
        else -> false
    }
}

internal fun String.codePoints32(): IntArray {
    val out = IntArray(codePointCount(0, length))
    var at = 0
    for (i in out.indices) {
        out[i] = codePointAt(at)
        at += Character.charCount(out[i])
    }
    return out
}

internal fun IntArray.text(start: Int = 0, end: Int = size): String = String(this, start, end - start)

/** Like Python's `str.strip()`. Kotlin's `trim()` keeps some characters that Python removes, and the reverse. */
internal fun String.strip(): String {
    var start = 0
    var end = length
    while (start < end && Characters.isSpace(this[start].code)) start++
    while (end > start && Characters.isSpace(this[end - 1].code)) end--
    return substring(start, end)
}
