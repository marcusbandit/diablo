package com.marcusrosado.diablo.app

import android.os.Looper
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.junit4.ComposeContentTestRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import com.marcusrosado.diablo.app.chat.Drafts
import com.marcusrosado.diablo.app.chat.Ear
import com.marcusrosado.diablo.app.japanese.Voice
import com.marcusrosado.diablo.app.ui.DiabloTheme
import com.marcusrosado.diablo.app.ui.Fold
import com.marcusrosado.diablo.app.ui.LocalFold
import com.marcusrosado.diablo.app.ui.Seam
import com.marcusrosado.diablo.core.FakeHub
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.EngineOptions
import com.marcusrosado.diablo.core.engine.Link
import com.marcusrosado.diablo.core.engine.MemoryDisk
import com.marcusrosado.diablo.core.engine.MemorySecrets
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.parseJson
import com.marcusrosado.diablo.core.room.MEAL_ROLL
import com.marcusrosado.diablo.core.room.dayAt
import java.io.File
import java.nio.file.Files
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.format.TextStyle
import java.time.temporal.ChronoUnit
import java.util.Locale
import kotlinx.serialization.json.JsonObject
import org.robolectric.Shadows.shadowOf

enum class Posture(val wide: Int, val high: Int, val seam: Seam = Seam.NONE, val bent: Boolean = false) {
    SLAB(411, 891), SIDEWAYS(891, 411), OPEN(840, 860, Seam.UPRIGHT), BOOK(840, 860, Seam.UPRIGHT, true), TABLE(860, 840, Seam.LEVEL, true), LONG(411, 2_100);

    fun fold(density: Float): Fold {
        val at = ((if (seam == Seam.LEVEL) high else wide) * density / 2).toInt()
        return if (seam == Seam.NONE) Fold() else Fold(seam, at, at, bent)
    }
}

private val TAKEN: LocalDate = LocalDate.parse("2026-12-26")
private val DATE = Regex("\\b20\\d\\d-\\d\\d-\\d\\d")
private val STAMP = Regex("(?<=[:\\[ ])1[78]\\d{8}(?=[.,}\\] ])")

fun nameOf(day: DayOfWeek): String = day.getDisplayName(TextStyle.FULL, Locale.ENGLISH)

private val WEEKDAYS = DayOfWeek.entries.associateBy(::nameOf)
private val WEEKDAY = Regex("(?<=every )(${WEEKDAYS.keys.joinToString("|")})")

fun sample(name: String): JsonObject {
    val off = ChronoUnit.DAYS.between(TAKEN, dayAt(MEAL_ROLL))
    val raw = Stage::class.java.getResource("/hub/$name.json")!!.readText()
    val dated = DATE.replace(raw) { LocalDate.parse(it.value).plusDays(off).toString() }
    val named = WEEKDAY.replace(dated) { nameOf(WEEKDAYS.getValue(it.value).plus(off)) }
    return parseJson(STAMP.replace(named) { (it.value.toLong() + off * 86_400).toString() }).obj!!
}

class Stage(private val rule: ComposeContentTestRule, private val name: String) : AutoCloseable {
    val hub = FakeHub()
    private val home = Files.createTempDirectory("stage").toFile()
    private val context = ApplicationProvider.getApplicationContext<android.app.Application>()
    val engine = Engine(EngineOptions(MemoryDisk(), MemorySecrets(), "Test phone", home, retryMs = 200, streamRetryMs = 50))
    val diablo = Diablo(engine, Drafts(context, engine, home), Choices(context), Ear(context), Voice(context))
    private var backs: androidx.activity.OnBackPressedDispatcher? = null
    var posture by mutableStateOf(Posture.SLAB)

    fun room(path: String, sample: String) {
        hub.rooms["GET $path"] = sample(sample)
    }

    fun gives(path: String, json: String) {
        hub.rooms["POST $path"] = parseJson(json).obj!!
    }

    fun sent(path: String): JsonObject {
        wait("a call to $path") { hub.asked.any { it.method == "POST" && it.path == path } }
        return hub.asked.last { it.method == "POST" && it.path == path }.body
    }

    fun back() {
        rule.runOnUiThread { backs!!.onBackPressed() }
        play(600)
    }

    fun full() {
        room("/v1/meals/days", "meals")
        room("/v1/workout/days", "workout")
        room("/v1/sections/workout/panel", "workout-panel")
        room("/v1/coach/words", "words")
        room("/v1/coach", "coach-last")
        room("/v1/coach/settings", "coach-settings")
        room("/v1/reminders", "reminders")
        room("/v1/calendars/agenda", "agenda")
        room("/v1/sections/calendar/panel", "calendar-panel")
        room("/v1/sections/groceries/panel", "groceries-panel")
        room("/v1/tasks", "tasks")
        room("/v1/needs", "needs")
        room("/v1/questions", "questions")
        room("/v1/components", "components")
        room("/v1/sections/diablo/messages", "messages")
    }

    fun show(paired: Boolean = true, content: @Composable () -> Unit) {
        rule.mainClock.autoAdvance = false
        engine.start()
        engine.setForeground(true)
        if (paired) engine.pairFrom("diablo-native://pair?host=${hub.base}&code=ABCD-EFGH")
        rule.setContent {
            backs = androidx.activity.compose.LocalOnBackPressedDispatcherOwner.current!!.onBackPressedDispatcher
            DiabloTheme {
                val density = androidx.compose.ui.platform.LocalDensity.current.density
                CompositionLocalProvider(LocalDiablo provides diablo, LocalFold provides posture.fold(density)) {
                    Box(Modifier.requiredSize(posture.wide.dp, posture.high.dp).testTag("stage")) { content() }
                }
            }
        }
        if (paired) wait("online") { engine.state.value.link == Link.ONLINE }
        play()
    }

    fun play(ms: Long = 1_200) {
        repeat((ms / 100).toInt()) {
            Thread.sleep(8)
            shadowOf(Looper.getMainLooper()).idle()
            rule.mainClock.advanceTimeBy(100)
        }
    }

    fun wait(why: String, ok: () -> Boolean) {
        repeat(200) {
            if (ok()) return
            Thread.sleep(20)
            play(100)
        }
        throw AssertionError("still waiting: $why")
    }

    fun shot(state: String = "") {
        val into = System.getProperty("diablo.shots").orEmpty().ifEmpty { return }
        rule.onNodeWithTag("stage").captureRoboImage(File(into, listOf(name, state, posture.name.lowercase()).filter { it.isNotEmpty() }.joinToString("-") + ".png"))
    }

    fun everywhere(state: String = "", check: (Posture) -> Unit = {}) {
        for (one in Posture.entries - Posture.LONG) {
            posture = one
            play()
            check(one)
            shot(state)
        }
        posture = Posture.LONG
        play()
        shot(state)
        posture = Posture.SLAB
        play(600)
    }

    override fun close() {
        engine.stop()
        hub.close()
        home.deleteRecursively()
    }
}
