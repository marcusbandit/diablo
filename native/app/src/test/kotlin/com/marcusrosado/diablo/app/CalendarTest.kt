package com.marcusrosado.diablo.app

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.marcusrosado.diablo.app.calendar.CalendarTile
import com.marcusrosado.diablo.app.home.Home
import com.marcusrosado.diablo.app.home.Nav
import com.marcusrosado.diablo.app.home.Place
import com.marcusrosado.diablo.app.ui.S
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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
class CalendarTest {
    @get:Rule val rule = createComposeRule()

    private val dinner = "Dinner with Alex Example"

    private fun page(name: String, set: Stage.() -> Unit = {}, act: Stage.(Nav) -> Unit) = Stage(rule, name).use { stage ->
        val nav = Nav(listOf(Place.CALENDAR))
        stage.full()
        stage.set()
        stage.diablo.choices.setWelcomed()
        stage.show { Home(nav) }
        stage.act(nav)
    }

    private fun sees(text: String) = rule.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()

    @Test
    fun everyPosture() = page("calendar") {
        wait("the days and the plan") { sees(dinner) && sees("BSc in Example Engineering") }
        everywhere()
    }

    @Test
    fun anEntryOpensAndBackClosesItFirst() = page("calendar") { nav ->
        wait("the days") { sees(dinner) }
        rule.onNodeWithText(dinner).performClick()
        play()
        rule.onNodeWithText("Example Street 12").assertIsDisplayed()
        shot("sheet")
        back()
        assertFalse(sees("Example Street 12"))
        assertEquals(Place.CALENDAR, nav.top)
        back()
        assertEquals(null, nav.top)
    }

    @Test
    fun aDayIsPickedAndLetGo() = page("calendar") {
        wait("the days") { sees(dinner) }
        val today = LocalDate.now()
        assertTrue(sees("Example Physics exam"))
        rule.onNode(hasContentDescription("Today, ", substring = true)).performClick()
        play()
        assertTrue(sees("Example Conference"))
        assertFalse(sees("Example Physics exam"))
        shot("day")
        rule.onNodeWithContentDescription(S.Dates.today).performClick()
        play()
        assertTrue(sees("Example Physics exam"))
        rule.onNodeWithContentDescription(S.Dates.later).performClick()
        play()
        val first = today.withDayOfMonth(1).plusMonths(1)
        assertTrue(sees("${first.month.name.lowercase().replaceFirstChar(Char::uppercase)} ${first.year}"))
    }

    @Test
    fun aWhatIfAndItsTerms() = page("calendar") {
        wait("the plan") { sees("Extra half year") }
        assertTrue(sees("Example Physics"))
        assertTrue(sees("${S.Dates.owed}, ${S.Dates.ects("15")}"))
        posture = Posture.LONG
        play()
        assertTrue(sees("EX090"))
        rule.onNodeWithText("Extra half year").performClick()
        play()
        assertFalse(sees("${S.Dates.owed}, ${S.Dates.ects("15")}"))
        shot("what-if")
    }

    @Test
    fun withoutCalendarsTheStudyPartStandsIn() = page("calendar", { hub.rooms.remove("GET /v1/calendars/agenda") }) {
        wait("the plan") { sees("BSc in Example Engineering") }
        assertFalse(sees(dinner))
    }

    @Test
    fun withoutEitherThereIsNoTile() = Stage(rule, "calendar-tile").use { stage ->
        stage.full()
        stage.hub.rooms.remove("GET /v1/calendars/agenda")
        stage.hub.rooms.remove("GET /v1/sections/calendar/panel")
        stage.show { CalendarTile {} }
        stage.wait("both asked") { stage.hub.asked.count { "calendar" in it.path } >= 2 }
        stage.play()
        assertFalse(sees(S.calendar))
    }

    @Test
    fun theTileHasTheNextFew() = Stage(rule, "calendar-tile").use { stage ->
        stage.full()
        stage.show { CalendarTile {} }
        stage.wait("the next") { sees(dinner) }
        assertTrue(sees("Example Conference"))
        assertFalse(sees("Pick spring courses"))
        stage.shot()
    }
}
