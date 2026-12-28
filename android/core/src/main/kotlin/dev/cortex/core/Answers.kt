package dev.cortex.core

import android.util.Log
import dev.cortex.data.CortexDatabase
import dev.cortex.data.SearchFilter
import dev.cortex.data.SearchHit
import dev.cortex.retrieval.AnswerSpan
import dev.cortex.retrieval.ShortAnswers
import kotlinx.coroutines.CancellationException
import java.text.Normalizer
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** @param place where it is in the text of the document, or null if it comes from the title or the date */
data class Answer(val text: String, val hit: SearchHit, val place: IntRange?)

/** Search and short answers. Without a Core pack it searches by words and finds no answers. */
class Answers(private val database: CortexDatabase, private val models: CoreModels) {
    suspend fun find(question: String, filter: SearchFilter = SearchFilter(), limit: Int = 30): List<SearchHit> {
        val space = models.space()
        val vector = if (space == null) null else safely { it.vector(question) }
        return database.search.find(question, space.takeIf { vector != null }, vector, filter, limit)
    }

    /**
     * None, one or two answers, the newer one first. Two if they differ and are about equally sure.
     *
     * @param hits from [find]. Only the first [PASSAGES] are read, because the limits were chosen with that number
     */
    suspend fun answer(question: String, hits: List<SearchHit>): List<Answer> {
        val read = hits.take(PASSAGES)
        val spans = spans(question, read) ?: return emptyList()
        val chosen = ShortAnswers.choose(spans, read.map { day(it) }, LEAST, MARGIN)
        // This never happened on the questions for choosing, so the measured scores hold with and without it.
        val twice = chosen.size == 2 && ShortAnswers.overlap(spans[chosen[0]]!!.text, spans[chosen[1]]!!.text)
        return (if (twice) listOf(chosen.maxBy { spans[it]!!.score }) else chosen).map { i ->
            val span = spans[i]!!
            val hit = read[i]
            // The text of the hit is the end of the passage. If joining accents changed its length, the place is not known.
            val before = passage(hit).length - hit.text.length
            val start = span.start - before
            val known = start >= 0 && hit.text.startsWith(span.text, start)
            Answer(span.text, hit, if (known) hit.start + start until hit.start + start + span.text.length else null)
        }
    }

    /** @return null without a working Core pack */
    suspend fun spans(question: String, hits: List<SearchHit>): List<AnswerSpan?>? =
        safely { core -> hits.map { core.span(question, passage(it)) } }

    private suspend fun <T> safely(block: (LoadedCore) -> T): T? = try {
        models.use(block)
    } catch (e: CancellationException) {
        throw e
    } catch (e: IllegalStateException) {
        // Words still find something. The message could quote the question, so it is not logged.
        Log.w("CortexCore", "A question failed: ${e.javaClass.name}")
        null
    }

    private fun passage(hit: SearchHit) =
        Normalizer.normalize(ShortAnswers.passageText(hit.title, hit.text, day(hit)), Normalizer.Form.NFC)

    companion object {
        /** Chosen together on questions for choosing, see `configs/answer_file.yaml`. */
        const val PASSAGES = 4
        const val LEAST = -7f
        const val MARGIN = 4f

        fun day(hit: SearchHit): String = SimpleDateFormat("yyyy-MM-dd", Locale.ROOT).format(Date(hit.capturedAt))

        private val FIRST_WORDS = (
            "what when where which who whom whose why how is are was were do does did can could will would should has have had may " +
                "in on at for from by to with until since about"
            ).split(' ').toSet()

        /**
         * CortexAnswer was only tested with real questions. For "glaze recipe" it would mark something anyway, so it is not asked.
         * It knows only English.
         */
        fun isQuestion(text: String): Boolean {
            val words = text.trim().lowercase().split(Regex("\\s+"))
            return words.size >= 3 && (words.last().endsWith("?") || words.first() in FIRST_WORDS)
        }
    }
}
