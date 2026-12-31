package com.marcusrosado.diablo.app.japanese

import android.content.Context
import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.marcusrosado.diablo.app.Choices
import com.marcusrosado.diablo.app.Rooms
import com.marcusrosado.diablo.app.chat.Ear
import com.marcusrosado.diablo.app.ui.S
import com.marcusrosado.diablo.app.ui.joined
import com.marcusrosado.diablo.assist.Aloud
import com.marcusrosado.diablo.assist.Question
import com.marcusrosado.diablo.assist.Timed
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.Said
import com.marcusrosado.diablo.core.flag
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.room.answerBody
import com.marcusrosado.diablo.core.room.confirmed
import com.marcusrosado.diablo.core.text
import java.net.URLEncoder
import java.util.UUID
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import com.marcusrosado.diablo.core.room.Open as Asked

private const val ANSWER_MS = 20_000L
private const val GRACE_MS = 1_500L
private const val AUTO_WAIT_MS = 45_000
private const val DUE_MS = 2_000L
const val SETTLE_MS = 300L

fun inPath(text: String): String = URLEncoder.encode(text, "UTF-8").replace("+", "%20")

class Voice(private val context: Context) {
    var saying by mutableStateOf(false)
        private set
    var playing by mutableStateOf<String?>(null)
        private set
    var failed by mutableStateOf<String?>(null)
        private set

    init {
        Aloud.listen { saying = it != Aloud.Phase.IDLE }
    }

    fun say(text: String, persona: String?) = Aloud.say(context, Aloud.Reply(0, text, persona, System.currentTimeMillis()))

    fun hush() {
        playing = null
        Aloud.stop(context)
    }

    fun toggle(key: String, text: String, persona: String?, clip: String? = null) {
        if (playing == key) return hush()
        playing = key
        failed = null
        Aloud.replay(context, Aloud.Reply(0, text, persona, System.currentTimeMillis(), {
            if (playing == key) playing = null
            if (it == Aloud.Heard.FAILED) failed = key
        }, clip))
    }

    fun forget(keys: Array<out String>) {
        if (failed in keys) failed = null
    }

    fun clip(path: String) = toggle(path, "", null, path)

    fun recording(which: String, key: String, mora: Int? = null) = toggle("$which:$key:${mora ?: ""}", "", null, "/v1/coach/$which/${inPath(key)}${mora?.let { "?mora=$it" }.orEmpty()}")
}

class Lesson(private val engine: Engine, private val rooms: Rooms, private val choices: Choices, private val ear: Ear, val voice: Voice, private val scope: CoroutineScope) {
    class Held(val text: String, val timed: Timed?)

    var busy by mutableStateOf(false)
        private set
    var fault by mutableStateOf<String?>(null)
    var draft by mutableStateOf("")
    var held by mutableStateOf<Held?>(null)
        private set
    var owed by mutableStateOf(false)
        private set
    var other by mutableIntStateOf(0)
        private set
    private var dueAt = 0L
    private var spoken: Held? = null
    private var grace: Job? = null

    private fun begin(aloud: Boolean) {
        owed = true
        dueAt = if (aloud) SystemClock.elapsedRealtime() + DUE_MS else 0
    }

    fun due(): Long = (dueAt - SystemClock.elapsedRealtime()).coerceAtLeast(0)

    fun arrive() = begin(false)

    private fun say(text: String, persona: String?): Boolean {
        if (!choices.io.value.listening || text.isBlank()) return false
        voice.say(text.replace(Regex("\\s+"), " ").trim(), persona ?: choices.agent.value)
        return true
    }

    fun start() = go {
        val who = choices.agent.value
        when (val said = engine.tell { it.send("POST", "/v1/coach/start", jsonOf("persona" to who)) }) {
            is Said.Ok -> begin(say(said.value.text("reply"), said.value.text("persona").ifEmpty { null }))
            is Said.No -> fault = S.offline
        }
    }

    fun stop() {
        quiet()
        voice.hush()
        go { if (engine.tell { it.send("POST", "/v1/coach/stop") } is Said.No) fault = S.offline }
    }

    private fun go(block: suspend () -> Unit) {
        if (busy) return
        busy = true
        fault = null
        scope.launch {
            block()
            busy = false
            rooms.again("coach")
        }
    }

    fun type(open: Asked) {
        val text = draft.trim()
        val kept = spoken?.takeIf { it.text == text }
        spoken = null
        draft = ""
        answer(open, text, kept?.timed)
    }

    fun answer(open: Asked, text: String, timed: Timed? = null) {
        if (text.isBlank() || busy) return
        quiet()
        val id = UUID.randomUUID().toString()
        go {
            val spokenBy = timed?.json(System.currentTimeMillis())
            val body = answerBody(text, open.id, id, spokenBy?.optString("by"), spokenBy?.optLong("words_ms"), spokenBy?.optLong("sent_ms"))
            when (val said = engine.tell { it.send("POST", "/v1/coach/answer", body, ANSWER_MS) }) {
                is Said.No -> {
                    if (draft.isBlank()) draft = text else if (text != HINT && text != UNKNOWN) draft = joined(text, draft)
                    fault = S.offline
                }
                is Said.Ok -> if (said.value.flag("other")) {
                    engine.send(text, where = listOf(S.japanese, open.big), agent = choices.agent.value)
                    other++
                } else begin(say(said.value.text("reply"), said.value.text("persona").ifEmpty { null }))
            }
        }
    }

    fun hear(open: Asked, auto: Boolean = false) {
        owed = false
        if (!auto) {
            voice.hush()
            grace?.cancel()
            held = null
        }
        val free = choices.io.value.handsFree
        ear.open(this, patient = true, answers = Question.of(open.id, open.hear), waitMs = if (auto) AUTO_WAIT_MS else null) { got ->
            if (!got.why.isNullOrEmpty()) fault = got.why
            if (got.text.isEmpty()) return@open
            val words = confirmed(got.text)
            when {
                words.isEmpty() -> held?.let { send(open, it) } ?: begin(false)
                !free || got.cut -> {
                    val whole = said(words, got.timed)
                    spoken = whole
                    draft = whole.text
                }
                else -> {
                    val now = said(words, got.timed)
                    draft = ""
                    held = now
                    grace?.cancel()
                    grace = scope.launch {
                        delay(GRACE_MS)
                        send(open, now)
                    }
                }
            }
        }
    }

    private fun said(words: String, timed: Timed?) = if (draft.isBlank()) Held(words, timed) else Held(joined(draft, words), null)

    private fun send(open: Asked, what: Held) {
        held = null
        answer(open, what.text, what.timed)
    }

    fun sendHeld(open: Asked) {
        val now = held ?: return
        grace?.cancel()
        send(open, now)
    }

    fun takeBack() {
        val now = held ?: return
        grace?.cancel()
        held = null
        spoken = now
        draft = now.text
    }

    fun confirms(open: Asked, words: String): Boolean = choices.io.value.handsFree && words.isNotBlank() && confirmed(words) != words.trim() && open.id.isNotEmpty()

    fun quiet() {
        owed = false
        grace?.cancel()
        held = null
        ear.drop(this)
    }
}
