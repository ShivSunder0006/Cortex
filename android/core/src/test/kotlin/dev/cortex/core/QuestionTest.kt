package dev.cortex.core

import dev.cortex.retrieval.ShortAnswers
import org.junit.Assert.assertEquals
import org.junit.Test

class QuestionTest {
    @Test
    fun `only questions are answered`() {
        for (question in listOf(
            "What is the budget?", "how hot is the kiln", "The kiln is how hot?", " Who fixed it ? ", "In which year did we move", "Did Ana call?",
        )) assertEquals(question, true, Answers.isQuestion(question))
        for (other in listOf("", " ", "?", "glaze", "stoneware glaze recipe", "why?", "Budget 2025", "kiln manual page 31")) {
            assertEquals(other, false, Answers.isQuestion(other))
        }
    }

    @Test
    fun `an answer inside the other one is the same answer`() {
        assertEquals(true, ShortAnswers.overlap("Adam optimizer", "the Adam"))
        assertEquals(true, ShortAnswers.overlap("1,200 euros", "1200"))
        assertEquals(false, ShortAnswers.overlap("120 euros", "12"))
        assertEquals(false, ShortAnswers.overlap("8 P100 GPUs", "Adam optimizer"))
    }
}
