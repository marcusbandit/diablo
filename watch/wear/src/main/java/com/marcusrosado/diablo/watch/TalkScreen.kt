package com.marcusrosado.diablo.watch

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.wear.compose.material3.Button
import androidx.wear.compose.material3.ButtonDefaults
import androidx.wear.compose.material3.CircularProgressIndicator
import androidx.wear.compose.material3.EdgeButton
import androidx.wear.compose.material3.EdgeButtonSize
import androidx.wear.compose.material3.FilledTonalButton
import androidx.wear.compose.material3.MaterialTheme
import androidx.wear.compose.material3.OutlinedButton
import androidx.wear.compose.material3.Text

/** Press and speak: listening, hearing, thinking, then his answer on screen and out loud. */
@Composable
fun TalkScreen(model: WatchModel, onListen: () -> Unit, onPair: () -> Unit, onLeave: () -> Unit) {
    DisposableEffect(Unit) { onDispose { model.endTalk() } }
    val talk = model.talk
    val type = rememberTextInput(stringResource(R.string.talk_type_label)) { model.send(it) }
    ListScreen(edge = { TalkEdge(talk, onListen, model::doneSpeaking) }) {
        item { Orb(talk, model.level) }
        item {
            val status = when (talk) {
                Talk.Listening -> R.string.talk_listening
                Talk.Hearing -> R.string.talk_hearing
                is Talk.Thinking -> R.string.talk_thinking
                else -> null
            }
            if (status != null) Body(stringResource(status), color = MaterialTheme.colorScheme.onSurface)
        }
        val said = when (talk) {
            is Talk.Thinking -> talk.said
            is Talk.Answered -> talk.said
            is Talk.Trouble -> talk.said
            else -> ""
        }
        if (said.isNotBlank()) item { Body(said, color = Ink.dim) }
        when (talk) {
            is Talk.Answered -> {
                if (talk.reply.text.isNotBlank()) {
                    item {
                        Body(talk.reply.text, color = if (talk.reply.persona == "milim") Ink.milim else MaterialTheme.colorScheme.onSurface, center = false)
                    }
                }
                val ask = talk.reply.ask
                if (ask != null && !ask.multi && ask.options.isNotEmpty()) {
                    item { Body(ask.question, color = MaterialTheme.colorScheme.tertiary) }
                    items(ask.options.size) { i ->
                        OptionButton(ask, i) { model.answer(ask, listOf(i), "") }
                    }
                }
                if (talk.speaking) {
                    item {
                        OutlinedButton(onClick = model::hush, modifier = Modifier.fillMaxWidth()) {
                            Glyph(R.drawable.ic_stop, size = 18.dp)
                            Text(stringResource(R.string.talk_hush))
                        }
                    }
                }
            }
            is Talk.Trouble -> {
                item {
                    val words = when (talk.problem) {
                        Problem.Unheard -> R.string.talk_unheard
                        Problem.NoMic -> R.string.talk_no_mic
                        Problem.Away -> R.string.talk_away
                        Problem.Unpaired -> R.string.talk_unpaired
                        Problem.Slow -> R.string.talk_slow
                        Problem.Failed -> R.string.talk_failed
                    }
                    Body(stringResource(words), color = Ink.trouble)
                }
                if (talk.problem == Problem.NoMic) {
                    item {
                        Button(onClick = onListen, modifier = Modifier.fillMaxWidth(), icon = { Glyph(R.drawable.ic_mic) }) {
                            Text(stringResource(R.string.talk_allow_mic))
                        }
                    }
                }
                if (talk.problem == Problem.Unpaired) {
                    item {
                        Button(onClick = onPair, modifier = Modifier.fillMaxWidth(), icon = { Glyph(R.drawable.ic_link) }) {
                            Text(stringResource(R.string.talk_pair))
                        }
                    }
                }
            }
            else -> Unit
        }
        if (talk !is Talk.Listening && talk !is Talk.Hearing && talk !is Talk.Thinking && model.paired) {
            item {
                FilledTonalButton(
                    onClick = type,
                    modifier = Modifier.fillMaxWidth(),
                    icon = { Glyph(R.drawable.ic_keyboard) },
                    label = { Text(stringResource(R.string.talk_type)) },
                )
            }
        }
    }
}

@Composable
private fun TalkEdge(talk: Talk, onListen: () -> Unit, onDone: () -> Unit) {
    when (talk) {
        Talk.Listening -> EdgeButton(onClick = onDone, buttonSize = EdgeButtonSize.Medium) {
            Glyph(R.drawable.ic_send, stringResource(R.string.talk_done_speaking))
        }
        Talk.Hearing, is Talk.Thinking -> EdgeButton(onClick = {}, enabled = false, buttonSize = EdgeButtonSize.Medium) {
            CircularProgressIndicator(modifier = Modifier.size(24.dp))
        }
        else -> EdgeButton(onClick = onListen, buttonSize = EdgeButtonSize.Medium) {
            Glyph(R.drawable.ic_mic, stringResource(R.string.talk_again))
        }
    }
}

/** His face in a ring that shows what he is doing, swelling with Marcus's voice while it listens. */
@Composable
private fun Orb(talk: Talk, level: Float) {
    val target = when (talk) {
        Talk.Listening -> Ink.listening
        Talk.Hearing, is Talk.Thinking -> Ink.attention
        is Talk.Answered -> if (talk.speaking) Ink.speaking else Color(0xFF545D67)
        is Talk.Trouble -> Ink.trouble
        Talk.Idle -> Color(0xFF545D67)
    }
    val ring by animateColorAsState(target, tween(300), label = "ring")
    val swell by animateFloatAsState(if (talk == Talk.Listening) 1f + level * 0.25f else 1f, tween(90), label = "swell")
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        Box(
            Modifier.size(64.dp).scale(swell).clip(CircleShape).background(ring),
            contentAlignment = Alignment.Center,
        ) {
            Face(56.dp)
        }
    }
}

@Composable
fun OptionButton(ask: Ask, i: Int, onClick: () -> Unit) {
    val option = ask.options[i]
    val recommended = ask.recommended == i
    Button(
        onClick = onClick,
        modifier = Modifier.fillMaxWidth(),
        colors = if (recommended) ButtonDefaults.buttonColors() else ButtonDefaults.filledTonalButtonColors(),
        label = { Text(option.label, maxLines = 3) },
        secondaryLabel = if (option.description.isNotBlank()) {
            { Text(option.description, maxLines = 3) }
        } else null,
    )
}
