package com.marcusrosado.diablo.watch

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.wear.compose.material3.Button
import androidx.wear.compose.material3.ButtonDefaults
import androidx.wear.compose.material3.EdgeButton
import androidx.wear.compose.material3.EdgeButtonSize
import androidx.wear.compose.material3.FilledTonalButton
import androidx.wear.compose.material3.ListHeader
import androidx.wear.compose.material3.MaterialTheme
import androidx.wear.compose.material3.OutlinedButton
import androidx.wear.compose.material3.Text
import com.marcusrosado.diablo.watch.FaceRig.Mood

/** The menu behind his face: type, what waits on him, messages, reminders and settings. */
@Composable
fun Menu(model: WatchModel, onTalk: () -> Unit, open: (String) -> Unit) {
    val type = rememberTextInput(stringResource(R.string.talk_type_label)) {
        model.send(it)
        open(Routes.HOME)
    }
    ListScreen(edge = {
        EdgeButton(onClick = onTalk, buttonSize = EdgeButtonSize.Medium) {
            Glyph(R.drawable.ic_mic, stringResource(R.string.home_talk))
        }
    }) {
        item {
            Box(Modifier.fillMaxWidth().height(56.dp), contentAlignment = Alignment.Center) {
                DiabloFace(Mood.Resting, { 0f }, still = model.ambient, modifier = Modifier.height(56.dp).fillMaxWidth())
            }
        }
        if (model.asks.isNotEmpty()) {
            item {
                Button(
                    onClick = { open(Routes.WAITING) },
                    modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.tertiary,
                        contentColor = MaterialTheme.colorScheme.onTertiary,
                        secondaryContentColor = MaterialTheme.colorScheme.onTertiary,
                        iconColor = MaterialTheme.colorScheme.onTertiary,
                    ),
                    icon = { Glyph(R.drawable.ic_ask) },
                    label = { Text(stringResource(R.string.home_waiting)) },
                    secondaryLabel = { Text(model.asks.size.toString()) },
                )
            }
        }
        if (model.paired) {
            item {
                FilledTonalButton(
                    onClick = type,
                    modifier = Modifier.fillMaxWidth(),
                    icon = { Glyph(R.drawable.ic_keyboard) },
                    label = { Text(stringResource(R.string.talk_type)) },
                )
            }
        }
        item {
            val last = model.lines.firstOrNull { !it.mine }
            FilledTonalButton(
                onClick = { open(Routes.MESSAGES) },
                modifier = Modifier.fillMaxWidth(),
                icon = { Glyph(R.drawable.ic_chat) },
                label = { Text(stringResource(R.string.home_messages)) },
                secondaryLabel = last?.let { { Text(it.text, maxLines = 1, overflow = TextOverflow.Ellipsis) } },
            )
        }
        item {
            val next = model.reminders.firstOrNull()
            FilledTonalButton(
                onClick = { open(Routes.REMINDERS) },
                modifier = Modifier.fillMaxWidth(),
                icon = { Glyph(R.drawable.ic_alarm) },
                label = { Text(stringResource(R.string.home_reminders)) },
                secondaryLabel = next?.let { { Text(it.text, maxLines = 1, overflow = TextOverflow.Ellipsis) } },
            )
        }
        item {
            FilledTonalButton(
                onClick = { open(Routes.SETTINGS) },
                modifier = Modifier.fillMaxWidth(),
                icon = { Glyph(R.drawable.ic_settings) },
                label = { Text(stringResource(R.string.home_settings)) },
            )
        }
    }
}

/** Everything that waits on him: questions and task cards. */
@Composable
fun Waiting(model: WatchModel, open: (String) -> Unit) {
    ListScreen {
        item { ListHeader { Text(stringResource(R.string.home_waiting)) } }
        val asks = model.asks
        if (asks.isEmpty()) item { Body(stringResource(R.string.ask_none)) }
        items(asks.size, key = { asks[it].id }) { i ->
            val ask = asks[i]
            Button(
                onClick = { open(Routes.ask(ask.id)) },
                modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.filledTonalButtonColors(),
                icon = { Glyph(R.drawable.ic_ask) },
                label = { Text(ask.header.ifBlank { ask.question }, maxLines = 2, overflow = TextOverflow.Ellipsis) },
                secondaryLabel = if (ask.header.isNotBlank()) {
                    { Text(ask.question, maxLines = 2, overflow = TextOverflow.Ellipsis) }
                } else null,
            )
        }
    }
}

/** His last reply in full, with what was said and the answers to a question in it. */
@Composable
fun ReplyScreen(model: WatchModel, onTalk: () -> Unit, onAnswered: () -> Unit) {
    val talk = model.talk as? Talk.Answered
    val color = if (talk?.reply?.persona == "milim") Ink.milim else MaterialTheme.colorScheme.onSurface
    val asking = MaterialTheme.colorScheme.tertiary
    ListScreen(edge = {
        EdgeButton(onClick = onTalk, buttonSize = EdgeButtonSize.Medium) {
            Glyph(R.drawable.ic_mic, stringResource(R.string.talk_again))
        }
    }) {
        if (talk == null) {
            item { Body(stringResource(R.string.messages_empty)) }
            return@ListScreen
        }
        if (talk.said.isNotBlank()) item { Body(talk.said, color = Ink.dim) }
        if (talk.reply.text.isNotBlank()) {
            talk.reply.text.split(Regex("\n\\s*\n")).filter { it.isNotBlank() }.forEach { part ->
                item { Body(part.trim(), color = color, center = false) }
            }
        }
        val ask = talk.reply.ask
        if (ask != null && !ask.multi && ask.options.isNotEmpty()) {
            item { Body(ask.question, color = asking) }
            items(ask.options.size) { i ->
                OptionButton(ask, i) {
                    model.answer(ask, listOf(i), "")
                    onAnswered()
                }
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
