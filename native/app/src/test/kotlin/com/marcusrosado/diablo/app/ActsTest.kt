package com.marcusrosado.diablo.app

import android.os.Looper
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.performTextInput
import com.marcusrosado.diablo.app.home.Home
import com.marcusrosado.diablo.app.home.Nav
import com.marcusrosado.diablo.app.home.Place
import com.marcusrosado.diablo.app.ui.S
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.assist.Talk
import com.marcusrosado.diablo.core.room.Open
import com.marcusrosado.diablo.core.room.Shade
import java.time.Duration
import java.util.concurrent.CountDownLatch
import kotlinx.coroutines.launch
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(application = android.app.Application::class, sdk = [36], qualifiers = "w1000dp-h2200dp-xhdpi")
class ActsTest {
    @get:Rule val rule = createComposeRule()

    private fun on(name: String, nav: Nav, set: Stage.() -> Unit = {}, paired: Boolean = true, act: Stage.() -> Unit) = Stage(rule, name).use { stage ->
        stage.full()
        stage.set()
        stage.diablo.choices.setWelcomed()
        stage.show(paired) { Home(nav) }
        stage.act()
    }

    private fun sees(text: String) = rule.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()
    private fun field(name: String) = rule.onNode(hasSetTextAction() and hasContentDescription(name))
    private fun Stage.press(label: String) {
        rule.onNodeWithContentDescription(label).performClick()
        play(700)
    }

    private fun Stage.tap(text: String) {
        rule.onAllNodesWithText(text).onLast().performClick()
        play(700)
    }

    @Test
    fun aMealIsLoggedInWords() = on("meals-said", Nav(listOf(Place.MEALS)), { gives("/v1/act", """{"message":"ok"}""") }) {
        field(S.Food.placeholder).performTextInput("Two eggs and toast")
        play(300)
        rule.onNodeWithContentDescription(S.Food.log).performClick()
        val act = sent("/v1/act")
        assertEquals(listOf("meals", "log", "Two eggs and toast"), listOf(act.text("module"), act.text("action"), act.obj("args")!!.text("text")))
        wait("the line to empty") { sees(S.Food.placeholder) }
    }

    @Test
    @Config(qualifiers = "w400dp-h900dp-xhdpi")
    fun wordsWithoutFoodBecomeAChat() {
        val nav = Nav(listOf(Place.MEALS))
        val chat = """{"message":"","chat":{"text":"Let's have a chat","section":"meals","agent":"milim","where":["Meal log field"],"sent":false}}"""
        on("meals-chat", nav, {
            gives("/v1/act", chat)
            hub.rooms.remove("GET /v1/sections/diablo/messages")
        }) {
            field(S.Food.placeholder).performTextInput("Let's have a chat")
            play(300)
            rule.onNodeWithContentDescription(S.Food.log).performClick()
            assertEquals("true", sent("/v1/act").obj("args")!!["chats"].toString())
            wait("the talk") { nav.top == null }
            val line = sent("/v1/chat")
            assertEquals(listOf("Let's have a chat", "milim", listOf("Meal log field")), listOf(line.text("text"), line.text("agent"), line.texts("where")))
            wait("her answer in the talk") { sees("You said Let's have a chat, sir.") }
            shot()
        }
    }

    private fun Stage.photo(): java.io.File = engine.copyFor("plate.jpg").also { file ->
        rule.runOnUiThread {
            val image = android.graphics.Bitmap.createBitmap(40, 30, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(android.graphics.Color.rgb(200, 120, 60)) }
            file.outputStream().use { image.compress(android.graphics.Bitmap.CompressFormat.JPEG, 80, it) }
            com.marcusrosado.diablo.app.chat.decode(file)
        }
    }

    private val Stage.uploads get() = hub.asked.count { it.method == "POST" && it.path == "/v1/files" }

    private val plate = """{"draft":{"what":"Curry and rice","seen":"two plates","kcal":550,"estimated":true,"photo":"p1","photos":["p1","p2"],"model":"test",
        "items":[{"name":"Rice","grams":180,"kcal":230,"n":{"carbs_g":50}},{"name":"Curry","grams":250,"kcal":320,"n":{"protein_g":14}}]}}"""

    @Test
    fun severalPhotosMakeOneMeal() = on("meals-photos", Nav(listOf(Place.MEALS)), { gives("/v1/act", """{"message":"ok"}""") }) {
        wait("the meals") { sees("Vegetable curry with rice") }
        val extra = photo()
        rule.runOnUiThread { diablo.kitchen.gather(listOf(photo(), photo()), 6) }
        play()
        rule.onNodeWithContentDescription(S.Food.removePhoto(2)).assertExists()
        rule.runOnUiThread { diablo.kitchen.gather(listOf(extra), 2) }
        play()
        assertTrue(sees(S.Food.most(2)))
        assertTrue(!extra.exists())
        assertEquals(2, diablo.kitchen.tray.size)
        field(S.Food.note).performTextInput("Half the rice")
        play(300)
        shot("tray")
        press(S.Food.estimate)
        wait("the photos kept with the fault") { sees(S.Food.photoFailed) }
        assertEquals(2, uploads)
        assertEquals(2, diablo.kitchen.tray.size)
        assertTrue(sees("Half the rice"))
        hub.rooms["POST /v1/meals/photo"] = com.marcusrosado.diablo.core.parseJson(plate).obj!!
        press(S.Food.estimate)
        wait("the plate") { sees(S.Food.logIt) }
        assertEquals(2, uploads)
        val asked = sent("/v1/meals/photo")
        assertEquals(2, asked.texts("files").distinct().size)
        assertEquals("Half the rice", asked.text("note"))
        assertTrue(diablo.kitchen.tray.isEmpty())
        shot("plate")
        tap(S.Food.logIt)
        val args = sent("/v1/act").obj("args")!!
        assertEquals("p1", args.text("photo"))
        assertEquals(listOf("p1", "p2"), args.texts("photos"))
    }

    @Test
    fun theAddMenuHoldsTheCamera() = on("meals-menu", Nav(listOf(Place.MEALS))) {
        wait("the meals") { sees("Vegetable curry with rice") }
        press(S.Attach.attach)
        assertTrue(sees(S.Food.photo) && sees(S.Food.choose) && sees(S.Food.scan))
    }

    @Test
    fun photosSwitchedOffHideTheCamera() = on("meals-nophotos", Nav(listOf(Place.MEALS)), {
        hub.rooms["GET /v1/meals/days"] = kotlinx.serialization.json.JsonObject(sample("meals") + ("photos" to com.marcusrosado.diablo.core.jsonOf("on" to false, "most" to 6)))
    }) {
        wait("the meals") { sees("Vegetable curry with rice") }
        press(S.Attach.attach)
        assertTrue(sees(S.Food.scan))
        assertTrue(!sees(S.Food.photo) && !sees(S.Food.choose))
    }

    @Test
    fun aMealOpensAndBackClosesItBeforeThePage() {
        val nav = Nav(listOf(Place.MEALS))
        on("meals-sheet", nav, { gives("/v1/act", """{"message":"ok"}""") }) {
            wait("the meals") { sees("Vegetable curry with rice") }
            rule.onNodeWithText("Vegetable curry with rice").performSemanticsAction(SemanticsActions.OnClick)
            play()
            rule.onNodeWithText(S.Food.addFood).assertExists()
            everywhere()
            back()
            assertEquals(Place.MEALS, nav.top)
            rule.onAllNodesWithText(S.Food.addFood).assertCountEquals(0)
            back()
            assertNull(nav.top)
        }
    }

    private val skyr = """{"state":"found","logged_at":null,"product":{"id":1,"code":"5700000000011","name":"Vanilla skyr","brand":"Example Dairy","basis":"g","serving":{"amount":150,"unit":"g"},"pack":{"amount":450,"unit":"g"},"values":{"kcal":63,"protein_g":10.6,"carbs_g":4.1,"sugar_g":4,"fat_g":0.2,"saturated_fat_g":0.1,"salt_g":0.1},"units":["serving","g","pack"],"missing":["fibre_g"]}}"""

    @Test
    fun aScannedProductIsLogged() {
        val nav = Nav(listOf(Place.MEALS, Place.SCAN))
        on("scan", nav, {
            gives("/v1/products/scan", skyr)
            gives("/v1/products/1/log", """{"id":9}""")
        }) {
            shot("look")
            field(S.Pack.code).performTextInput("5700000000011")
            play(300)
            press(S.Pack.find)
            assertEquals("5700000000011", sent("/v1/products/scan").text("text"))
            wait("the product") { sees("Vanilla skyr") }
            everywhere("amount")
            rule.onNodeWithText(S.Pack.edit).performSemanticsAction(SemanticsActions.OnClick)
            play()
            everywhere("label")
            back()
            rule.onNodeWithText(S.Pack.log).performClick()
            val log = sent("/v1/products/1/log")
            assertEquals(1.0, log.number("amount")!!, 0.0)
            assertEquals("serving", log.text("unit"))
            wait("the food log again") { nav.top == Place.MEALS }
        }
    }

    @Test
    fun anUnknownProductOffersItsLabel() = on("scan-unknown", Nav(listOf(Place.SCAN)), { gives("/v1/products/scan", """{"state":"missing","code":"5700000000028","own":false}""") }) {
        field(S.Pack.code).performTextInput("5700000000028")
        play(300)
        press(S.Pack.find)
        wait("why not") { sees(S.Pack.trouble.getValue("missing")) }
        shot()
        rule.onNodeWithText(S.Pack.byHand).assertIsDisplayed()
    }

    @Test
    fun setsAreLogged() = on("sets", Nav(listOf(Place.WORKOUT)), { gives("/v1/act", """{"message":"ok"}""") }) {
        wait("the week") { sees(S.Train.week) }
        tap(S.Train.log)
        shot("pick")
        field(S.Train.exercise).performTextInput("dip")
        play(400)
        rule.onAllNodesWithText("Dips").onFirst().performClick()
        play()
        everywhere("amounts")
        tap(S.Train.effort.toMap().getValue("hard"))
        tap(S.Train.log)
        val act = sent("/v1/act")
        assertEquals("workout", act.text("module"))
        assertEquals("dips", act.obj("args")!!.text("exercise"))
        assertEquals("hard", act.obj("args")!!.text("effort"))
        assertTrue(act.obj("args")!!["reps"].list.isNotEmpty())
    }

    @Test
    fun oneSetCanDifferFromTheRest() = on("oneset", Nav(listOf(Place.WORKOUT)), { gives("/v1/act", """{"message":"ok"}""") }) {
        wait("the week") { sees(S.Train.week) }
        tap(S.Train.log)
        field(S.Train.exercise).performTextInput("pull-up")
        play(400)
        rule.onAllNodesWithText("Pull-ups").onLast().performClick()
        play()
        rule.onNodeWithText(S.Train.lastTime("6, 6, 5")).assertIsDisplayed()
        rule.onNodeWithContentDescription(S.Train.setNumber(3)).performClick()
        play(400)
        rule.onAllNodesWithContentDescription(S.Train.more).onLast().performClick()
        play()
        shot()
        tap(S.Train.log)
        val reps = sent("/v1/act").obj("args")!!["reps"].list.map { it.number!!.toInt() }
        assertEquals(3, reps.size)
        assertEquals(reps[0], reps[1])
        assertEquals(reps[0] + 1, reps[2])
    }

    @Test
    fun unpairingForgetsWhatTheRoomsHeld() = on("forget", Nav(listOf(Place.WORKOUT))) {
        wait("the panel") { diablo.rooms["workout-panel"].data != null }
        val job = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Default).launch { engine.unpair() }
        wait("unpaired") { job.isCompleted }
        assertNull(diablo.rooms["workout-panel"].data)
    }

    @Test
    fun wordsAreFilteredByTheirColour() = on("words", Nav(listOf(Place.JAPANESE))) {
        wait("the words") { sees(S.Learn.last) }
        val green = S.Learn.shades.getValue(Shade.GREEN)
        rule.onAllNodesWithText(green).onLast().performSemanticsAction(SemanticsActions.OnClick)
        play(500)
        shot("green")
        rule.onNodeWithText("ありがとう").performSemanticsAction(SemanticsActions.OnClick)
        play()
        shot("one")
    }

    private fun covers(text: String) = assertTrue(rule.onAllNodesWithText(text, substring = true, ignoreCase = true).fetchSemanticsNodes().isEmpty())

    private fun Stage.word(from: String) {
        room("/v1/coach/examples", from)
        play()
        rule.onAllNodesWithText(S.Learn.shades.getValue(Shade.GREEN)).onLast().performSemanticsAction(SemanticsActions.OnClick)
        play(500)
        rule.onNodeWithText("ありがとう").performSemanticsAction(SemanticsActions.OnClick)
        wait("the examples") { sees(sample(from).objects("examples").first().text("sentence")) }
    }

    @Test
    fun aWordShowsItsExamples() = on("word", Nav(listOf(Place.JAPANESE))) {
        wait("the words") { sees(S.Learn.last) }
        word("examples")
        for (one in sample("examples").objects("examples")) assertTrue(sees(one.text("sentence")) && sees(one.text("meaning")))
        everywhere()
    }

    @Test
    fun aRecordingThatFailedIsForgottenWithItsWord() = on("word-failed", Nav(listOf(Place.JAPANESE))) {
        wait("the words") { sees(S.Learn.last) }
        word("examples")
        rule.onNodeWithContentDescription(S.Learn.playSlower("ありがとう")).performSemanticsAction(SemanticsActions.OnClick)
        wait("the failure") { sees(S.Learn.playFailed) }
        back()
        rule.onNodeWithText("ありがとう").performSemanticsAction(SemanticsActions.OnClick)
        wait("the examples") { sees("I drink tea") }
        assertTrue(!sees(S.Learn.playFailed))
    }

    @Test
    fun anExampleKeepsBackWhatTheHubKeepsBack() = on("word-asked", Nav(listOf(Place.JAPANESE))) {
        wait("the words") { sees(S.Learn.last) }
        word("examples-while-asked")
        assertTrue(rule.onAllNodesWithText("").fetchSemanticsNodes().isEmpty())
        for (one in sample("examples").objects("examples")) covers(one.text("meaning"))
        shot()
    }

    @Test
    fun aNewWordIsTaught() = on("taught", Nav(listOf(Place.JAPANESE)), { room("/v1/coach", "coach-taught"); quiet("/v1/coach/say") }) {
        wait("the lesson") { sees(S.Learn.newWord) }
        val card = sample("coach-taught").obj("session")!!.obj("was")!!.obj("card")!!
        assertTrue(sees(card.text("tip")) && sees(card.text("meaning")))
        assertEquals(listOf(true, true, false, false), card.objects("examples").map { sees(it.text("sentence")) || sees(it.text("meaning")) })
        everywhere()
        rule.onNodeWithText(S.Learn.more(2)).performSemanticsAction(SemanticsActions.OnClick)
        play()
        for (one in card.objects("examples")) assertTrue(sees(one.text("sentence")) && sees(one.text("meaning")))
        shot("more")
        val first = card.objects("examples").first()
        for ((label, path) in listOf(S.Learn.playOne(first.text("sentence")) to first.text("audio"), S.Learn.playSlower(card.text("word")) to card.text("slow"))) {
            rule.onNodeWithContentDescription(label).performSemanticsAction(SemanticsActions.OnClick)
            rule.runOnIdle { assertEquals(path, diablo.lesson.voice.playing) }
            rule.onNodeWithContentDescription(label).performSemanticsAction(SemanticsActions.OnClick)
            rule.runOnIdle { assertNull(diablo.lesson.voice.playing) }
        }
    }

    @Test
    fun aKnownWordKeepsItsExamplesShort() = on("known", Nav(listOf(Place.JAPANESE)), { room("/v1/coach", "coach-known") }) {
        wait("the answered line") { sees("I like cats") }
        assertTrue(!sees(S.Learn.newWord) && !sees("where is the cat"))
        everywhere()
        rule.onNodeWithText(S.Learn.more(1)).performSemanticsAction(SemanticsActions.OnClick)
        play()
        assertTrue(sees("where is the cat"))
        shot("more")
    }

    @Test
    fun anOpenQuestionGivesNothingAway() = on("new-asked", Nav(listOf(Place.JAPANESE)), { room("/v1/coach", "coach-new-asked") }) {
        wait("the question") { sees("水") }
        for (told in listOf("water", "水をください", "me zoo")) covers(told)
        assertTrue(!sees(S.Learn.newWord))
        everywhere()
    }

    @Test
    fun anAnswerIsTyped() = on("answer", Nav(listOf(Place.JAPANESE)), {
        room("/v1/coach", "coach-asking")
        gives("/v1/coach/answer", """{"reply":"Just so.","verdict":"right"}""")
    }) {
        wait("the question") { sees(S.Learn.hint) }
        shot()
        field(S.Learn.placeholder).performTextInput("weather")
        play(300)
        rule.onAllNodesWithContentDescription(S.send).onFirst().performClick()
        assertEquals("weather", sent("/v1/coach/answer").text("text"))
    }

    private fun Stage.dictate(said: String) = rule.runOnUiThread {
        diablo.lesson.hear(Open("q1", "say", "", "", "", "", "", null, "", null))
        Talk.dictated!!.invoke(said, null, null)
    }

    private fun practising(name: String, handsFree: Boolean, act: Stage.() -> Unit) = on(name, Nav(listOf(Place.JAPANESE)), {
        room("/v1/coach", "coach-asking")
        gives("/v1/coach/answer", """{"reply":"Just so.","verdict":"right"}""")
        diablo.choices.setIo(Io(listening = false, speaking = false, handsFree = handsFree))
    }) {
        wait("the question") { sees(S.Learn.hint) }
        act()
    }

    @Test
    fun whatIsSaidJoinsWhatWasTyped() = practising("answer-joined", handsFree = false) {
        field(S.Learn.placeholder).performTextInput("mizu")
        play(300)
        dictate("wo kudasai")
        play(300)
        assertEquals("mizu wo kudasai", diablo.lesson.draft)
    }

    @Test
    fun sayingItAgainReplacesTheHeldAnswer() = practising("answer-again", handsFree = true) {
        dictate("mitsu")
        rule.runOnUiThread { assertEquals("mitsu", diablo.lesson.held?.text) }
        dictate("mizu")
        rule.runOnUiThread { assertEquals("mizu", diablo.lesson.held?.text) }
        rule.runOnUiThread { shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(2)) }
        assertEquals("mizu", sent("/v1/coach/answer").text("text"))
        assertEquals(1, hub.asked.count { it.path == "/v1/coach/answer" })
    }

    @Test
    fun anAnswerTypedAheadWaitsForTheLastOne() = practising("answer-ahead", handsFree = false) {
        val gate = CountDownLatch(1)
        hub.gates["/v1/coach/answer"] = gate
        field(S.Learn.placeholder).performTextInput("mizu")
        play(300)
        field(S.Learn.placeholder).performImeAction()
        wait("the first answer") { hub.asked.any { it.path == "/v1/coach/answer" } }
        field(S.Learn.placeholder).performTextInput("tenki")
        play(300)
        field(S.Learn.placeholder).performImeAction()
        play(300)
        assertEquals("tenki", diablo.lesson.draft)
        gate.countDown()
    }

    @Test
    fun practiceIsSetUp() = on("practice-settings", Nav(listOf(Place.JAPANESE))) {
        wait("the page") { sees(S.Learn.last) }
        rule.onNodeWithContentDescription(S.Learn.settings).performClick()
        play()
        wait("the settings") { sees(S.Learn.length) }
        everywhere()
    }

    @Test
    fun aQuestionIsAnsweredFromTheOverview() = on("asks", Nav()) {
        wait("the asks") { sees(S.needs(4)) }
        tap(S.needs(4))
        play()
        shot()
        back()
        rule.onAllNodesWithText(S.needs).assertCountEquals(0)
    }

    @Test
    fun aHubWithNothingYetIsCalm() {
        val nav = Nav()
        on("empty", nav, { hub.rooms.clear() }) {
            everywhere("chat")
            for (place in listOf(Place.MEALS, Place.WORKOUT, Place.JAPANESE)) {
                nav.open(place)
                play()
                shot(place.name.lowercase())
            }
        }
    }

    @Test
    fun aNewLogStartsEmpty() {
        val nav = Nav(listOf(Place.MEALS))
        on("new", nav, {
            hub.rooms["GET /v1/meals/days"] = com.marcusrosado.diablo.core.jsonOf("today" to com.marcusrosado.diablo.core.room.dayAt(4).toString(), "days" to emptyList<Any>(), "goals" to emptyList<Any>())
            hub.rooms["GET /v1/workout/days"] = com.marcusrosado.diablo.core.jsonOf("today" to com.marcusrosado.diablo.core.room.dayAt(7).toString(), "days" to emptyList<Any>())
            hub.rooms["GET /v1/coach"] = com.marcusrosado.diablo.core.jsonOf("on" to false, "language" to com.marcusrosado.diablo.core.jsonOf("name" to "Japanese"))
            hub.rooms["GET /v1/coach/words"] = com.marcusrosado.diablo.core.jsonOf("words" to com.marcusrosado.diablo.core.jsonOf())
        }) {
            wait("a day with nothing") { sees(S.Food.nothing) }
            play()
            shot("meals")
            nav.open(Place.WORKOUT)
            wait("a week with nothing") { sees(S.Train.week) }
            play()
            shot("workout")
            nav.open(Place.JAPANESE)
            wait("no practice") { sees(S.Learn.empty) }
            play()
            shot("japanese")
        }
    }

    @Test
    fun withoutAHubEveryPageSaysHowToPair() {
        val nav = Nav()
        on("unpaired", nav, paired = false) {
            rule.onNodeWithText(S.Link.unpaired).assertIsDisplayed()
            nav.open(Place.MEALS)
            play()
            play()
            shot("meals")
            tap(S.Pair.pair)
            shot("sheet")
        }
    }

    @Test
    fun aLineIsSentAndAnswered() = on("sent", Nav(), { hub.rooms.clear() }) {
        field(S.Chat.talkTo("Diablo")).performTextInput("Hello")
        play(300)
        rule.onNodeWithContentDescription(S.send).performClick()
        wait("his answer") { sees("You said Hello, sir.") }
        shot()
    }
}
