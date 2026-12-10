package com.marcusrosado.diablo.watch

import androidx.compose.foundation.focusable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.rotary.onRotaryScrollEvent
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.watch.FaceRig.Mood
import kotlinx.coroutines.delay
import kotlin.math.abs

/** What his face shows for where a talk is. */
fun moodOf(talk: Talk, asleep: Boolean, away: Boolean): Mood = when (talk) {
    Talk.Listening -> Mood.Listening
    Talk.Hearing, is Talk.Thinking -> Mood.Thinking
    is Talk.Answered -> if (talk.speaking) Mood.Talking else Mood.Resting
    is Talk.Trouble -> Mood.Sorry
    Talk.Idle -> if (asleep) Mood.Asleep else if (away) Mood.Sorry else Mood.Resting
}

/**
 * Home is his face, filling the round screen. A tap talks: he listens, thinks, then answers out
 * loud with his mouth moving, and the reply sits under his face. A tap while he listens sends,
 * a tap while he speaks hushes him. Long press, a swipe up or a turn of the crown opens the
 * menu; a tap on the reply opens it in full.
 */
@Composable
fun Home(model: WatchModel, onTalk: () -> Unit, open: (String) -> Unit) {
    val talk = model.talk
    var pokes by remember { mutableIntStateOf(0) }
    var asleep by remember { mutableStateOf(false) }
    var napping by remember { mutableStateOf(false) }
    LaunchedEffect(talk, pokes, model.ambient) {
        if (napping && talk == Talk.Idle) {
            napping = false
            asleep = true
            return@LaunchedEffect
        }
        napping = false
        asleep = false
        val busy = talk == Talk.Listening || talk == Talk.Hearing || talk is Talk.Thinking || (talk as? Talk.Answered)?.speaking == true
        if (busy || model.ambient) return@LaunchedEffect
        delay(if (talk is Talk.Answered || talk is Talk.Trouble) READ_MS else NAP_MS)
        if (talk != Talk.Idle) {
            napping = true
            model.endTalk()
        } else {
            asleep = true
        }
    }
    val mood = if (model.ambient) Mood.Asleep else moodOf(talk, asleep, model.paired && model.away)
    val tap by rememberUpdatedState<() -> Unit> {
        pokes += 1
        when {
            !model.paired -> open(Routes.PAIR)
            talk == Talk.Listening -> model.doneSpeaking()
            talk == Talk.Hearing || talk is Talk.Thinking -> Unit
            talk is Talk.Answered && talk.speaking -> model.hush()
            else -> onTalk()
        }
    }
    val menu by rememberUpdatedState<() -> Unit> {
        pokes += 1
        open(Routes.MENU)
    }
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
    val swipe = with(LocalDensity.current) { 40.dp.toPx() }
    val describe = stringResource(R.string.home_talk)
    var turned by remember { mutableStateOf(0f) }

    val said = when (talk) {
        is Talk.Thinking -> talk.said
        else -> ""
    }
    val reply = (talk as? Talk.Answered)?.reply
    val trouble = (talk as? Talk.Trouble)?.problem
    val raised = !model.ambient && (talk == Talk.Listening || talk == Talk.Hearing || said.isNotBlank() ||
        (reply != null && reply.text.isNotBlank()) || trouble != null || (talk == Talk.Idle && model.paired && model.away))

    FaceStage(
        mood = mood,
        still = model.ambient || mood == Mood.Asleep,
        voice = model::voiceLevel,
        ring = { if (model.talk == Talk.Listening) model.level else model.voiceLevel() },
        raised = raised,
        ink = if (model.ambient) Ink.dim else null,
        modifier = Modifier
            .fillMaxSize()
            .semantics { contentDescription = describe }
            .onRotaryScrollEvent {
                turned += it.verticalScrollPixels
                if (abs(turned) > swipe) {
                    turned = 0f
                    menu()
                }
                true
            }
            .focusRequester(focus)
            .focusable()
            .pointerInput(Unit) {
                detectTapGestures(onTap = { tap() }, onLongPress = { menu() })
            }
            .pointerInput(Unit) {
                var pulled = 0f
                detectVerticalDragGestures(
                    onDragStart = { pulled = 0f },
                    onDragEnd = { if (pulled < -swipe) menu() },
                    onVerticalDrag = { _, dy -> pulled += dy },
                )
            },
        words = if (!raised) null else {
            {
                when {
                    talk == Talk.Listening -> StageWords(stringResource(R.string.talk_listening), Ink.listening, big = true)
                    talk == Talk.Hearing -> StageWords(stringResource(R.string.talk_hearing), Ink.attention, big = true)
                    said.isNotBlank() -> StageWords(said, Ink.dim, lines = 3)
                    reply != null -> {
                        val color = if (reply.persona == "milim") Ink.milim else Ink.text
                        StageWords(
                            reply.text,
                            color,
                            lines = 3,
                            modifier = Modifier.pointerInput(Unit) { detectTapGestures { open(Routes.REPLY) } },
                        )
                    }
                    trouble != null -> StageWords(stringResource(troubleWords(trouble)), Ink.trouble, lines = 3)
                    else -> StageWords(stringResource(R.string.home_away), Ink.trouble, lines = 2)
                }
            }
        },
        action = when {
            model.ambient -> null
            !model.paired -> {
                { StagePill(stringResource(R.string.home_connect), R.drawable.ic_link, fill = Ink.diablo, ink = Ink.onDiablo) { open(Routes.PAIR) } }
            }
            reply?.ask != null && (talk as? Talk.Answered)?.speaking != true -> {
                { StagePill(stringResource(R.string.home_answer), R.drawable.ic_ask, fill = Ink.attention, ink = Ink.attentionInk) { open(Routes.REPLY) } }
            }
            !raised && model.asks.isNotEmpty() -> {
                { CountPill(model.asks.size) { open(Routes.WAITING) } }
            }
            else -> null
        },
    )
}

fun troubleWords(problem: Problem): Int = when (problem) {
    Problem.Unheard -> R.string.talk_unheard
    Problem.NoMic -> R.string.talk_no_mic
    Problem.Away -> R.string.talk_away
    Problem.Unpaired -> R.string.talk_unpaired
    Problem.Slow -> R.string.talk_slow
    Problem.Failed -> R.string.talk_failed
}

private const val NAP_MS = 20_000L
private const val READ_MS = 45_000L
