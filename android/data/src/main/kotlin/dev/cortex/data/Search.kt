package dev.cortex.data

import androidx.sqlite.SQLiteStatement

/**
 * @param from first moment that counts
 * @param before first moment that does not
 * @param kinds empty means all
 * @param documentId search only this document
 */
data class SearchFilter(
    val from: Long? = null,
    val before: Long? = null,
    val kinds: Set<DocumentKind> = emptySet(),
    val documentId: Long? = null,
)

/** @param start position of [text] in the document, see [Library.text] */
data class SearchHit(
    val chunkId: Long,
    val documentId: Long,
    val title: String,
    val kind: DocumentKind,
    val capturedAt: Long,
    val page: Int,
    val start: Int,
    val heading: String,
    val text: String,
    val score: Double,
)

/**
 * Keyword search (BM25) and vector search, joined with reciprocal rank fusion as in `fusion.py`.
 *
 * The search model knows English only. For a question in Hindi the keywords therefore come first and the vectors only fill up.
 */
class Search internal constructor(private val database: CortexDatabase) {
    /** Without a [space] and [vector] it searches by keyword only. */
    fun find(
        question: String,
        space: VectorSpace? = null,
        vector: FloatArray? = null,
        filter: SearchFilter = SearchFilter(),
        limit: Int = 10,
    ): List<SearchHit> {
        require((space == null) == (vector == null)) { "A vector needs its space" }
        val allowed = conditions(filter)
        val values = mutableListOf<Any>()
        val rankings = mutableListOf<String>()
        val keywordsFirst = isDevanagari(question)
        FtsQuery.from(question)?.let {
            values += it
            // The plus sign stops SQLite from running the whole keyword search once per allowed chunk.
            rankings += """
                SELECT id, row_number() OVER (ORDER BY closeness, id) AS position, ${if (keywordsFirst) 1 else 0} AS bonus FROM (
                    SELECT rowid AS id, rank AS closeness FROM chunk_fts
                    WHERE chunk_fts MATCH ?${values.size} ${allowed?.let { ids -> "AND +rowid IN ($ids)" }.orEmpty()}
                    ORDER BY rank, rowid LIMIT $CANDIDATES
                )
            """
        }
        if (space != null && vector != null) {
            values += space.quantize(vector)
            // Among equally close vectors sqlite-vec prefers the last one, the reference the first one. With some
            // extra candidates, the order is decided here. The plus sign hides that order from sqlite-vec, which
            // refuses any but its own.
            rankings += """
                SELECT id, row_number() OVER (ORDER BY +distance, id) AS position, 0 AS bonus FROM (
                    SELECT chunk_id AS id, distance FROM ${space.table}
                    WHERE embedding MATCH vec_int8(?${values.size}) AND k = ${CANDIDATES + EXTRA_FOR_TIES}
                    ${allowed?.let { ids -> "AND chunk_id IN ($ids)" }.orEmpty()}
                )
            """
        }
        if (rankings.isEmpty()) return emptyList()
        values += limit
        val sql = """
            WITH fused AS (
                SELECT id, ${if (keywordsFirst) "max" else "sum"}(bonus + 1.0 / ($RRF_K + position)) AS score
                FROM (${rankings.joinToString(" UNION ALL ")})
                WHERE position <= $CANDIDATES GROUP BY id
            )
            SELECT $COLUMNS, score FROM fused JOIN chunk ON chunk.id = fused.id JOIN document ON document.id = chunk.document_id
            ORDER BY score DESC, chunk.id LIMIT ?${values.size}
        """
        return database.read { db ->
            db.query(sql, *values.toTypedArray(), row = ::hit)
        }
    }

    /** One passage, or null if its document was deleted. */
    fun passage(chunkId: Long): SearchHit? = database.read { db ->
        db.query("SELECT $COLUMNS, 0.0 FROM chunk JOIN document ON document.id = document_id WHERE chunk.id = ?", chunkId, row = ::hit).firstOrNull()
    }

    private fun hit(row: SQLiteStatement): SearchHit {
        val start = row.getLong(6).toInt()
        return SearchHit(
            chunkId = row.getLong(0),
            documentId = row.getLong(1),
            title = row.getText(2),
            kind = DocumentKind.of(row.getText(3)),
            capturedAt = row.getLong(4),
            page = row.getLong(5).toInt(),
            start = start,
            heading = row.getText(8),
            text = row.getText(9).takeLast(row.getLong(7).toInt() - start),
            score = row.getDouble(10),
        )
    }

    /**
     * The words of [hits] that match the question, as places in their text. SQLite decides what matches, so "firing" also
     * finds "fired". Very common words like "the" are left out, unless the question has no others.
     */
    fun matches(question: String, hits: List<SearchHit>): Map<Long, List<IntRange>> {
        val query = FtsQuery.from(question) ?: return emptyMap()
        if (hits.isEmpty()) return emptyMap()
        val textLengths = hits.associate { it.chunkId to it.text.length }
        val marked = database.read { db ->
            db.query(
                "SELECT rowid, search_text, highlight(chunk_fts, 0, '$OPEN', '$CLOSE') FROM chunk_fts " +
                    "WHERE chunk_fts MATCH ? AND +rowid IN (${textLengths.keys.joinToString()})",
                query,
            ) { Triple(it.getLong(0), it.getText(1), it.getText(2)) }
        }
        return marked.associate { (id, text, withMarks) ->
            // The title and heading come first in the searched text.
            val before = text.length - textLengths.getValue(id)
            val places = places(text, withMarks).filter { it.first >= before }
            val rare = places.filter { text.substring(it).lowercase() !in COMMON_WORDS }
            id to rare.ifEmpty { places }.map { it.first - before..it.last - before }
        }
    }

    private fun places(text: String, marked: String): List<IntRange> {
        val places = mutableListOf<IntRange>()
        var at = 0
        var start = 0
        for (letter in marked) {
            when (letter) {
                OPEN -> start = at
                CLOSE -> places += start until at
                else -> at++
            }
        }
        // The text itself could hold these signs. Then the places are wrong, and no marks are better than wrong ones.
        return if (at == text.length) places else emptyList()
    }

    /** SQL for the allowed chunks, or null if all are. Holds only numbers and our own names, nothing a person typed. */
    private fun conditions(filter: SearchFilter): String? {
        val conditions = listOfNotNull(
            filter.from?.let { "captured_at >= $it" },
            filter.before?.let { "captured_at < $it" },
            filter.documentId?.let { "document_id = $it" },
            filter.kinds.takeIf { it.isNotEmpty() }?.joinToString(prefix = "kind IN (", postfix = ")") { "'${it.id}'" },
        )
        if (conditions.isEmpty()) return null
        return "SELECT chunk.id FROM chunk JOIN document ON document.id = document_id WHERE ${conditions.joinToString(" AND ")}"
    }

    internal companion object {
        /** Most letters are Devanagari. Vowel signs are no letters. */
        fun isDevanagari(question: String): Boolean {
            val letters = question.codePoints().filter(Character::isLetter).toArray()
            return 2 * letters.count { it in 0x0900..0x097F } > letters.size
        }

        // The same as in fusion.py.
        private const val RRF_K = 60
        private const val CANDIDATES = 30
        private const val EXTRA_FOR_TIES = 30
        private const val COLUMNS = "chunk.id, document.id, title, kind, captured_at, page, start_at, end_at, heading, search_text"

        private const val OPEN = '\u0002'
        private const val CLOSE = '\u0003'

        // Only for the marks on the screen. The search itself uses all words, as it was measured.
        private val COMMON_WORDS = (
            "a an and are as at be by can did do does for from had has have how i in is it its me my of on or our that the " +
                "their there they this to was we were what when where which who why will with you your"
        ).split(' ').toSet()
    }
}
