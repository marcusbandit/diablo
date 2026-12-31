package com.marcusrosado.diablo.app

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import com.marcusrosado.diablo.app.home.Home
import com.marcusrosado.diablo.app.home.Nav
import com.marcusrosado.diablo.app.home.Place
import com.marcusrosado.diablo.app.ui.S
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.room.readReminders
import com.marcusrosado.diablo.core.text
import java.time.format.DateTimeFormatter
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(application = android.app.Application::class, sdk = [36], qualifiers = "w1000dp-h2200dp-xhdpi")
class RemindersTest {
    @get:Rule val rule = createComposeRule()

    private fun on(name: String, nav: Nav = Nav(listOf(Place.REMINDERS)), set: Stage.() -> Unit = {}, act: Stage.() -> Unit) = Stage(rule, name).use { stage ->
        stage.full()
        stage.set()
        stage.diablo.choices.setWelcomed()
        stage.show { Home(nav) }
        stage.act()
    }

    private fun sees(text: String) = rule.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()

    @Test
    fun whatIsComingStandsByDay() = on("reminders") {
        wait("the reminders") { sees("Water the plants") }
        everywhere()
        rule.onNodeWithText(S.Remind.held).assertExists()
    }

    @Test
    fun aReminderIsCancelled() = on("reminders-sheet", set = { gives("/v1/act", """{"message":"Cancelled"}""") }) {
        wait("the reminders") { sees("Water the plants") }
        rule.onAllNodesWithText("Water the plants").onLast().performClick()
        play()
        everywhere()
        back()
        assertEquals(false, sees(S.Remind.cancel))
        rule.onAllNodesWithText("Water the plants").onLast().performClick()
        play()
        rule.onNodeWithText(S.Remind.cancel).performClick()
        val act = sent("/v1/act")
        assertEquals(listOf("reminders", "cancel", "4"), listOf(act.text("module"), act.text("action"), act.obj("args")!!["id"].toString()))
        wait("the sheet to close") { !sees(S.Remind.cancel) }
    }

    @Test
    fun nothingSetIsSaid() = on("reminders-empty", set = { hub.rooms["GET /v1/reminders"] = com.marcusrosado.diablo.core.jsonOf("reminders" to emptyList<Any>()) }) {
        wait("the empty page") { sees(S.Remind.empty) }
        everywhere()
    }

    @Test
    @Config(qualifiers = "w400dp-h900dp-xhdpi")
    fun aNewReminderIsAskedForInTheOneComposer() {
        val nav = Nav(listOf(Place.REMINDERS))
        on("reminders-ask", nav) {
            wait("the reminders") { sees("Water the plants") }
            rule.onNode(hasSetTextAction() and hasContentDescription(Place.REMINDERS.hint)).performTextInput("Remind me to stretch at six")
            play(300)
            rule.onNodeWithContentDescription(S.send).performClick()
            assertEquals("Remind me to stretch at six", sent("/v1/chat").text("text"))
            wait("the talk") { nav.top == null }
        }
    }

    @Test
    fun aRepeatingOneStandsOnTheDayAndTimeItSays() = on("reminders-repeat") {
        wait("the reminders") { sees("Water the plants") }
        val said = Regex("every (\\w+) at (\\d\\d:\\d\\d)")
        val again = readReminders(sample("reminders"))!!.filter { said.matches(it.every) }
        assertEquals(2, again.size)
        for (r in again) {
            val (day, time) = said.matchEntire(r.every)!!.destructured
            val at = r.local()!!
            assertEquals(time, at.format(DateTimeFormatter.ofPattern("HH:mm")))
            if (day != "day") assertEquals(day, nameOf(at.dayOfWeek))
            assertTrue(sees(time) && sees(r.every.replaceFirstChar(Char::uppercase)))
        }
    }

    @Test
    fun theOverviewOpensThePage() {
        val nav = Nav()
        on("reminders-open", nav, { hub.rooms["GET /v1/questions"] = com.marcusrosado.diablo.core.jsonOf("questions" to emptyList<Any>()) }) {
            posture = Posture.OPEN
            wait("the tile") { sees("Water the plants") }
            rule.onNode(hasText(S.reminders) and hasClickAction()).performSemanticsAction(SemanticsActions.OnClick)
            play()
            assertEquals(Place.REMINDERS, nav.top)
            rule.onNodeWithText(S.Alerts.off).assertIsDisplayed()
        }
    }
}
