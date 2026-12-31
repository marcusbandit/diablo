package com.marcusrosado.diablo.app

import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.marcusrosado.diablo.app.home.Home
import com.marcusrosado.diablo.app.home.Nav
import com.marcusrosado.diablo.app.home.Place
import com.marcusrosado.diablo.app.ui.S
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(application = android.app.Application::class, sdk = [36], qualifiers = "w1000dp-h2200dp-xhdpi")
class PagesTest {
    @get:Rule val rule = createComposeRule()

    private fun page(name: String, vararg place: Place, set: Stage.() -> Unit = {}, act: Stage.() -> Unit) = Stage(rule, name).use { stage ->
        stage.full()
        stage.set()
        stage.diablo.choices.setWelcomed()
        stage.show { Home(Nav(place.toList())) }
        stage.act()
    }

    private fun sees(text: String) = rule.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()

    @Test
    fun chat() = page("chat") {
        wait("the newest line") { sees("Five ideas within a short walk, sir.") }
        everywhere { if (it.seam != com.marcusrosado.diablo.app.ui.Seam.NONE) rule.onAllNodesWithText(S.needs(4)).assertCountEquals(0) }
        rule.onNodeWithContentDescription(S.menuOpen).performClick()
        play()
        rule.onNodeWithText(S.meals).assertIsDisplayed()
        shot("menu")
    }

    @Test
    fun meals() = page("meals", Place.MEALS) {
        wait("the day") { sees(S.Food.pace) }
        everywhere()
    }

    @Test
    fun workout() = page("workout", Place.WORKOUT) {
        wait("the week") { sees(S.Train.week) }
        everywhere()
    }

    @Test
    fun japanese() = page("japanese", Place.JAPANESE) {
        wait("the last session") { sees(S.Learn.last) }
        everywhere()
    }

    @Test
    fun practice() = page("practice", Place.JAPANESE, set = { room("/v1/coach", "coach-tone") }) {
        wait("the question") { sees(S.Learn.ask("repeat", "Japanese")) }
        everywhere()
    }

    @Test
    fun welcome(): Unit = Stage(rule, "welcome").use { stage ->
        stage.show(paired = false) { Home() }
        for (title in listOf(S.Welcome.chat, S.Welcome.food, S.Welcome.train, S.Welcome.learn, S.Pair.title)) {
            stage.wait(title) { sees(title) }
            if (title == S.Welcome.food) stage.everywhere()
            if (title != S.Pair.title) rule.onNodeWithText(S.Welcome.next).performClick()
        }
        stage.everywhere("pair")
        rule.onNodeWithText(S.Pair.later).performClick()
        stage.play()
        rule.onNodeWithText(S.Link.unpaired).assertIsDisplayed()
        Unit
    }

    @Test
    fun alertsAreTheLastStep(): Unit = Stage(rule, "welcome-alerts").use { stage ->
        stage.full()
        stage.show { Home() }
        rule.onNodeWithText(S.Welcome.skip).performClick()
        stage.wait("paired") { sees(S.Pair.paired) }
        rule.onNodeWithText(S.Welcome.next).performClick()
        stage.wait("the ask") { sees(S.Alerts.payoff) }
        stage.everywhere()
        rule.onNodeWithText(S.Pair.later).performClick()
        stage.play()
        rule.onNodeWithText(S.Alerts.payoff).assertDoesNotExist()
        Unit
    }

    @Test
    fun settings() = page("settings", Place.SETTINGS) {
        wait("the page") { sees(S.Alerts.title) }
        everywhere()
    }
}
