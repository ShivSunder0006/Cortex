package dev.cortex.parser

import dev.cortex.retrieval.TextCleaner

enum class FileKind { TEXT, PDF }

/** Order and names are only used between two processes of the same app version. */
enum class PageState {
    TEXT,

    /**
     * The text is kept, but many words lack letters, because the file does not say what those are. Common in Hindi PDFs.
     */
    INCOMPLETE,

    /** Read from the picture of the page by a model. It can contain mistakes that look right. */
    RECOGNIZED,

    /** Nothing on it. */
    EMPTY,

    /** A picture that covers most of the page, and no usable text. */
    SCAN,

    /** Has text, but its font does not say which letters it stands for. */
    UNREADABLE,

    /** This page is broken, the others may be fine. */
    DAMAGED,
    ;

    val hasText get() = this == TEXT || this == INCOMPLETE || this == RECOGNIZED
}

/** @property message a string resource that says it to the user */
enum class ParseFailure(val message: Int) {
    LOCKED(R.string.parser_locked),
    DAMAGED(R.string.parser_damaged),
    NOT_TEXT(R.string.parser_not_text),
    TOO_LARGE(R.string.parser_too_large),
    TIMEOUT(R.string.parser_timeout),
    CRASHED(R.string.parser_crashed),
}

/** @param text empty unless [state] has text */
data class ParsedPage(val text: String, val state: PageState)

sealed interface ParseResult {
    /** One entry for each page, in order, so the position is the page number minus one. */
    data class Success(val pages: List<ParsedPage>) : ParseResult
    data class Failure(val reason: ParseFailure) : ParseResult
}

/**
 * What one document may cost. Pages and text are far above normal books. Times do not count while Android has frozen
 * the app in the background, so they are added up in small steps and not taken from a clock.
 */
internal object Limits {
    const val PDF_BYTES = 300L shl 20
    const val TEXT_BYTES = 20L shl 20
    const val PAGES = 5_000
    const val PAGE_CHARS = 1_000_000
    const val DOCUMENT_CHARS = 20_000_000
    const val OVERFLOW_BYTES = 1L shl 30
    const val PAGE_MILLIS = 30_000L

    /** Opening reads the whole file once, so it may take longer than a page. */
    const val OPEN_FACTOR = 4
    const val DOCUMENT_MILLIS = 120 * 60_000L
}

/**
 * Cleans the pages and adds what separates them, so that all of them joined are a clean document.
 *
 * A sentence often goes on on the next page. A blank line would cut it in two, so it is only added after a finished one.
 */
fun cleanPages(pages: List<ParsedPage>, kind: FileKind): List<ParsedPage> {
    var clean = pages.map { it.copy(text = TextCleaner.clean(it.text)) }
    if (kind == FileKind.PDF) clean = joinSplitWords(clean)
    val last = clean.indexOfLast { it.text.isNotEmpty() }
    return clean.mapIndexed { i, page ->
        when {
            page.text.isEmpty() && page.state.hasText -> page.copy(state = PageState.EMPTY)
            page.text.isEmpty() || i == last -> page
            page.text.last() in SENTENCE_ENDS -> page.copy(text = page.text + "\n\n")
            else -> page.copy(text = page.text + "\n")
        }
    }
}

/**
 * Joins words that were split at the end of a line, because nobody would find "representa-" and "tion". The hyphen
 * stays if the document writes the word with one elsewhere, as in "fine-tuned", and never without, or if there are more, as in
 * "state-of-the-art".
 */
private fun joinSplitWords(pages: List<ParsedPage>): List<ParsedPage> {
    if (pages.none { SPLIT_WORD.containsMatchIn(it.text) }) return pages
    val whole = mutableSetOf<String>()
    for (page in pages) WORD.findAll(page.text).forEach { whole += it.value.lowercase() }
    return pages.map { page ->
        page.copy(
            text = SPLIT_WORD.replace(page.text) {
                val (start, end) = it.destructured
                val inChain = page.text.getOrNull(it.range.first - 1) == '-' || page.text.getOrNull(it.range.last + 1) == '-'
                val known = "$start-$end".lowercase() in whole && "$start$end".lowercase() !in whole
                if (inChain || known) "$start-$end" else "$start$end"
            },
        )
    }
}

private val WORD = Regex("""\p{L}+(?:-\p{L}+)?""")

/** Only before a lowercase letter: "Anglo-\nAmerican" is not a split word. */
private val SPLIT_WORD = Regex("""(?<!\p{L})(\p{L}*\p{Ll})-\n(\p{Ll}\p{L}*)""")

private const val SENTENCE_ENDS = ".!?:\"')]\u201d\u2019\u0964"
