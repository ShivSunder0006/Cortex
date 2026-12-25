package dev.cortex.data

/**
 * Turns what a person typed into a safe FTS5 query.
 *
 * FTS5 has its own query language, so raw input such as `C++ "notes` or `cost-benefit` is a
 * syntax error or means something else. Each word becomes a quoted string, joined with OR.
 */
object FtsQuery {
    private val word = Regex("[\\p{L}\\p{M}\\p{N}_]+")

    /** Null when there is nothing to search for. */
    fun from(input: String): String? =
        word.findAll(input)
            .map { it.value.lowercase() }
            .distinct()
            .take(MAX_WORDS)
            .joinToString(" OR ") { "\"$it\"" }
            .ifEmpty { null }

    private const val MAX_WORDS = 32
}
