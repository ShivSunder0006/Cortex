package dev.cortex.data

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class QuestionLanguageTest {
    @Test
    fun `the language of most letters counts`() {
        assertTrue(Search.isDevanagari("दिल्ली कहाँ है?"))
        assertTrue(Search.isDevanagari("PDF में क्या लिखा है?"))
        assertFalse(Search.isDevanagari("What does नमस्ते mean?"))
        assertFalse(Search.isDevanagari("42?"))
        assertFalse(Search.isDevanagari(""))
    }
}
