package dev.cortex.app

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** The whole app, with its real database, as a person uses it. It removes what it wrote. */
@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class AppTest {
    @get:Rule
    val rule = createAndroidComposeRule<MainActivity>()

    private fun wait(text: String, substring: Boolean = false) =
        rule.waitUntilAtLeastOneExists(hasText(text, substring) and !hasSetTextAction(), 20_000)

    @Test
    fun writeSearchOpenTurnDelete() {
        val word = "raku" + System.nanoTime()
        val title = "Log $word"
        val sentence = "The pot was fired while it glowed."
        wait("What are you looking for?")
        rule.onNode(hasText("Add") and hasClickAction()).performClick()
        wait("Write a note")
        rule.onAllNodesWithText("Write a note").onLast().performClick()
        rule.onNode(hasSetTextAction()).performTextInput("$title\n\n$sentence Then it cooled in sawdust.")

        // Leaving asks first, and turning the phone loses nothing.
        rule.onNodeWithContentDescription("Back").performClick()
        rule.onNodeWithText("Keep writing").performClick()
        rule.activityRule.scenario.recreate()
        rule.onNodeWithText("Save").performClick()
        wait(title)

        rule.onNodeWithText("Ask or search").performClick()
        rule.onNode(hasSetTextAction()).performTextInput("firing $word")
        wait("Found in your library")
        wait(sentence, substring = true)
        rule.onNode(hasText(title, substring = true) and hasClickAction() and !hasSetTextAction()).performClick()
        wait("Match 1 of 1")
        rule.activityRule.scenario.recreate()
        wait("Match 1 of 1")

        // Back to the same results, then into the document again.
        rule.onNodeWithContentDescription("Back").performClick()
        wait("Found in your library")
        rule.onNode(hasSetTextAction()).assertTextContains("firing $word")
        rule.onNode(hasText(title, substring = true) and hasClickAction() and !hasSetTextAction()).performClick()
        wait("Match 1 of 1")
        rule.onNodeWithContentDescription("More actions").performClick()
        rule.onNodeWithText("Delete").performClick()
        wait("Delete this document?")
        rule.onNodeWithText("Delete").performClick()
        // With models and other documents on the phone, the search by meaning may still find something else.
        rule.waitUntilDoesNotExist(hasText(title, substring = true), 20_000)
        rule.onNode(hasSetTextAction()).assertTextContains("firing $word")
    }

    @Test
    fun everyLicenseCanBeRead() {
        wait("What are you looking for?")
        rule.onNode(hasText("Settings") and hasClickAction()).performClick()
        rule.onNodeWithText("Licenses").performScrollTo().performClick()
        val texts = components(rule.activity.assets).filter { it.text != null }
        for (component in texts) {
            wait("Cortex is built with the work of others", substring = true)
            rule.onNode(hasScrollToNodeAction()).performScrollToNode(hasText(component.name))
            rule.onNodeWithText(component.name).performClick()
            wait(licenseText(rule.activity.assets, component.text!!).first())
            rule.activityRule.scenario.onActivity { it.onBackPressedDispatcher.onBackPressed() }
            rule.waitForIdle()
            rule.onNode(hasScrollToNodeAction()).performScrollToIndex(0)
        }
    }
}
