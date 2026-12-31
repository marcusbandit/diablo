package com.marcusrosado.diablo.app

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.isToggleable
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import com.marcusrosado.diablo.app.groceries.GroceryTile
import com.marcusrosado.diablo.app.home.Home
import com.marcusrosado.diablo.app.home.Nav
import com.marcusrosado.diablo.app.home.Place
import com.marcusrosado.diablo.app.ui.S
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.room.Groceries
import com.marcusrosado.diablo.core.room.Grocery
import com.marcusrosado.diablo.core.room.Often
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import java.util.concurrent.CountDownLatch
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

private const val PANEL = "/v1/sections/groceries/panel"

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(application = android.app.Application::class, sdk = [36], qualifiers = "w1000dp-h2200dp-xhdpi")
class GroceriesTest {
    @get:Rule val rule = createComposeRule()

    private val milk = Grocery(1, "Oat milk")
    private val pears = Grocery(2, "Pears")
    private val bread = Grocery(3, "Rye bread")

    private fun Stage.has(list: Groceries) {
        val rows = { from: List<Grocery> -> from.map { jsonOf("id" to it.id, "name" to it.name) } }
        val panel = jsonOf("section" to "groceries", "objects" to listOf(jsonOf("kind" to "groceries", "need" to rows(list.need), "got" to rows(list.got), "home" to rows(list.home), "often" to list.often.map { jsonOf("name" to it.name, "times" to it.times) })))
        hub.rooms["GET $PANEL"] = panel
        hub.rooms["POST /v1/act"] = jsonOf("ok" to true, "message" to "", "panel" to panel)
    }

    private fun page(name: String, list: Groceries? = null, act: Stage.() -> Unit) = Stage(rule, name).use { stage ->
        stage.full()
        list?.let { stage.has(it) }
        stage.diablo.choices.setWelcomed()
        stage.show { Home(Nav(listOf(Place.GROCERIES))) }
        stage.wait("the list") { sees(S.Shop.buy) || sees(S.Shop.empty) }
        stage.act()
    }

    private fun sees(text: String) = rule.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()
    private fun top(text: String) = rule.onNodeWithText(text).getUnclippedBoundsInRoot().top
    private fun tap(text: String) = rule.onNodeWithText(text).performSemanticsAction(SemanticsActions.OnClick)
    private fun type(text: String) = rule.onNode(hasSetTextAction() and hasContentDescription(S.Shop.placeholder)).performTextInput(text)
    private val Stage.acts get() = hub.asked.filter { it.method == "POST" && it.path == "/v1/act" }.map { it.body }
    private val Stage.asks get() = acts.map { it.text("action") to it.obj("args")!!.whole("id") }

    @Test
    fun everyPosture() = page("groceries") {
        everywhere()
        type("Lemons, rice cakes")
        play(300)
        shot("typed")
    }

    @Test
    fun aTickShowsAtOnceAndMovesTheRowWhenHeIsDone() = page("groceries-tick", Groceries(listOf(milk, pears), listOf(bread))) {
        val gate = CountDownLatch(1)
        hub.gates["/v1/act"] = gate
        val at = top("Oat milk")
        has(Groceries(listOf(pears), listOf(milk, bread)))
        tap("Oat milk")
        play(200)
        rule.onNodeWithText("Oat milk").assertIsOn()
        assertEquals(at, top("Oat milk"))
        play(1_800)
        assertTrue(top("Oat milk") > top(S.Shop.bought))
        gate.countDown()
        wait("the answer") { diablo.basket.held == null }
        rule.onNodeWithText("Oat milk").assertIsOn()
        assertEquals(listOf("bought" to 1L), asks)
    }

    @Test
    fun aRowTickedTwiceQuicklyStaysPut() = page("groceries-twice", Groceries(listOf(milk, pears), listOf(bread))) {
        val at = top("Oat milk")
        tap("Oat milk")
        play(200)
        tap("Oat milk")
        play(200)
        rule.onNodeWithText("Oat milk").assertIsOff()
        assertEquals(at, top("Oat milk"))
        wait("both answers") { diablo.basket.held == null }
        play(2_000)
        assertEquals(at, top("Oat milk"))
        assertEquals(listOf("bought" to 1L, "unbought" to 1L), asks)
    }

    @Test
    fun anItemAddedWhileTappingHasItsSeatToo() = page("groceries-seat", Groceries(listOf(milk), listOf(bread), often = listOf(Often("Tofu", 3)))) {
        val gate = CountDownLatch(1)
        hub.gates["/v1/act"] = gate
        val row = hasText("Tofu") and isToggleable()
        tap("Tofu")
        play(200)
        val at = rule.onNode(row).getUnclippedBoundsInRoot().top
        rule.onNode(row).performSemanticsAction(SemanticsActions.OnClick)
        play(200)
        rule.onNode(row).assertIsOn()
        assertEquals(at, rule.onNode(row).getUnclippedBoundsInRoot().top)
        gate.countDown()
    }

    @Test
    fun aDoubleTapOnACrossRemovesOneItem() = page("groceries-cross", Groceries(listOf(milk, pears))) {
        has(Groceries(listOf(pears)))
        rule.onNodeWithContentDescription(S.Shop.remove("Oat milk")).performClick()
        rule.onNodeWithContentDescription(S.Shop.remove("Pears")).performClick()
        wait("the answer") { diablo.basket.held == null }
        assertTrue(sees("Pears") && !sees("Oat milk"))
        assertEquals(listOf("remove" to 1L), asks)
    }

    @Test
    fun severalThingsAreAddedAtOnce() = page("groceries-add", Groceries(listOf(milk))) {
        val gate = CountDownLatch(1)
        hub.gates["/v1/act"] = gate
        has(Groceries(listOf(milk, pears, bread)))
        type("pears, rye bread")
        play(300)
        rule.onNodeWithContentDescription(S.Shop.add).performClick()
        play(300)
        assertTrue(sees("Pears") && sees("Rye bread") && sees(S.Shop.placeholder))
        tap("Pears")
        gate.countDown()
        wait("both answers") { diablo.basket.held == null }
        assertEquals(listOf("Pears", "Rye bread"), acts[0].obj("args")!!.texts("names"))
        assertEquals("bought" to 2L, asks[1])
    }

    @Test
    fun anAddedItemComesIntoView() = page("groceries-view") {
        posture = Posture.TABLE
        play()
        val gate = CountDownLatch(1)
        hub.gates["/v1/act"] = gate
        hub.rooms["POST /v1/act"] = jsonOf("message" to "")
        type("lemons")
        play(300)
        rule.onNodeWithContentDescription(S.Shop.add).performClick()
        play(2_000)
        shot()
        rule.onNodeWithText("Lemons").assertIsDisplayed()
        gate.countDown()
        wait("the answer") { diablo.basket.held == null }
    }

    @Test
    fun aFailedChangeGoesBackAndSaysWhy() = page("groceries-failed", Groceries(listOf(milk, pears))) {
        hub.rooms.remove("POST /v1/act")
        tap("Oat milk")
        wait("the reason") { diablo.basket.fault != null }
        wait("the row as it was") { diablo.basket.held == null }
        play(300)
        rule.onNodeWithText("Oat milk").assertIsOff()
        assertTrue(sees(diablo.basket.fault!!))
        shot()
        type("tofu")
        play(300)
        rule.onNodeWithContentDescription(S.Shop.add).performClick()
        wait("the words back") { diablo.basket.words == "Tofu" }
        assertTrue(!diablo.basket.fault.isNullOrEmpty())
    }

    @Test
    fun oftenBoughtRemoveAndClear() = page("groceries-rest") {
        tap("Tofu")
        play(300)
        tap(S.Shop.clear)
        play(300)
        rule.onNodeWithContentDescription(S.Shop.remove("Spinach")).performClick()
        wait("the answers") { acts.size == 3 && diablo.basket.held == null }
        assertEquals(listOf("add" to null, "clear" to null, "remove" to 28L), asks)
        assertEquals(listOf("Tofu"), acts[0].obj("args")!!.texts("names"))
    }

    @Test
    fun usedUpIsSent() = page("groceries-used", Groceries(home = listOf(bread))) {
        assertTrue(sees(S.Shop.empty))
        tap(S.Shop.used)
        wait("the answer") { diablo.basket.held == null }
        assertEquals(listOf("used" to 3L), asks)
        shot()
    }

    @Test
    fun theTileCountsWhatToBuy() {
        Stage(rule, "groceries-tile").use { stage ->
            stage.has(Groceries(listOf(milk, pears), listOf(bread)))
            stage.show { GroceryTile {} }
            stage.wait("the names") { sees("Oat milk, Pears") }
            assertTrue(sees("2") && sees(S.Shop.toBuy))
        }
    }

    @Test
    fun noPartNoTile() = Stage(rule, "groceries-none").use { stage ->
        stage.show { GroceryTile {} }
        stage.wait("the hub to be asked") { stage.hub.asked.any { it.path == PANEL } }
        stage.play()
        assertTrue(!sees(S.groceries))
    }
}
