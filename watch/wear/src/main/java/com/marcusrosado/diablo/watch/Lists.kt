package com.marcusrosado.diablo.watch

import android.text.format.DateUtils
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.wear.compose.material3.Button
import androidx.wear.compose.material3.Card
import androidx.wear.compose.material3.CheckboxButton
import androidx.wear.compose.material3.CircularProgressIndicator
import androidx.wear.compose.material3.EdgeButton
import androidx.wear.compose.material3.FilledTonalButton
import androidx.wear.compose.material3.ListHeader
import androidx.wear.compose.material3.MaterialTheme
import androidx.wear.compose.material3.Text

private fun who(line: Line, you: String, diablo: String, milim: String) = when {
    line.mine -> you
    line.persona == "milim" -> milim
    else -> diablo
}

private fun ago(ts: Long): String =
    DateUtils.getRelativeTimeSpanString(ts * 1000, System.currentTimeMillis(), DateUtils.MINUTE_IN_MILLIS, DateUtils.FORMAT_ABBREV_RELATIVE).toString()

@Composable
fun Messages(model: WatchModel, open: (Long) -> Unit) {
    val you = stringResource(R.string.you)
    val diablo = stringResource(R.string.diablo)
    val milim = stringResource(R.string.milim)
    ListScreen {
        item { ListHeader { Text(stringResource(R.string.home_messages)) } }
        val lines = model.lines
        if (lines.isEmpty()) {
            item {
                if (!model.loaded && model.paired) CircularProgressIndicator(modifier = Modifier.size(32.dp))
                else Body(stringResource(R.string.messages_empty))
            }
        }
        items(lines.size, key = { lines[it].id }) { i ->
            val line = lines[i]
            Card(onClick = { open(line.id) }, modifier = Modifier.fillMaxWidth()) {
                Text(
                    who(line, you, diablo, milim) + "  " + ago(line.ts),
                    style = MaterialTheme.typography.labelSmall,
                    color = speakerColor(line),
                )
                Text(line.text, maxLines = 4, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}

@Composable
fun LineScreen(model: WatchModel, id: Long) {
    val line = model.lines.firstOrNull { it.id == id }
    ListScreen {
        if (line == null) {
            item { Body(stringResource(R.string.messages_empty)) }
            return@ListScreen
        }
        item {
            Text(
                who(line, stringResource(R.string.you), stringResource(R.string.diablo), stringResource(R.string.milim)) + "  " + ago(line.ts),
                style = MaterialTheme.typography.labelMedium,
                color = speakerColor(line),
            )
        }
        line.text.split(Regex("\n\\s*\n")).filter { it.isNotBlank() }.forEach { part ->
            item { Body(part.trim(), color = MaterialTheme.colorScheme.onSurface, center = false) }
        }
    }
}

@Composable
fun AskScreen(model: WatchModel, id: String, onAnswer: (Ask, List<Int>, String) -> Unit) {
    val ask = model.asks.firstOrNull { it.id == id }
    val picks = remember(id) { mutableStateListOf<Int>() }
    val words = rememberTextInput(stringResource(R.string.ask_words)) { text ->
        ask?.let { onAnswer(it, picks.toList(), text) }
    }
    val edge: (@Composable androidx.compose.foundation.layout.BoxScope.() -> Unit)? = if (ask != null && ask.multi) {
        {
            EdgeButton(onClick = { onAnswer(ask, picks.toList(), "") }, enabled = picks.isNotEmpty()) {
                Text(stringResource(R.string.ask_send))
            }
        }
    } else null
    ListScreen(edge = edge) {
        if (ask == null) {
            item { Body(stringResource(R.string.ask_none)) }
            return@ListScreen
        }
        if (ask.header.isNotBlank()) item { ListHeader { Text(ask.header, color = MaterialTheme.colorScheme.tertiary) } }
        item { Body(ask.question, color = MaterialTheme.colorScheme.onSurface) }
        items(ask.options.size) { i ->
            if (ask.multi) {
                val option = ask.options[i]
                CheckboxButton(
                    checked = i in picks,
                    onCheckedChange = { on -> if (on) picks.add(i) else picks.remove(i) },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text(option.label, maxLines = 3) },
                    secondaryLabel = if (option.description.isNotBlank()) {
                        { Text(option.description, maxLines = 3) }
                    } else null,
                )
            } else {
                OptionButton(ask, i) { onAnswer(ask, listOf(i), "") }
            }
        }
        if (ask.words) {
            item {
                FilledTonalButton(
                    onClick = words,
                    modifier = Modifier.fillMaxWidth(),
                    icon = { Glyph(R.drawable.ic_keyboard) },
                    label = { Text(stringResource(R.string.ask_words)) },
                )
            }
        }
    }
}

@Composable
fun Reminders(model: WatchModel) {
    ListScreen {
        item { ListHeader { Text(stringResource(R.string.home_reminders)) } }
        val list = model.reminders
        if (list.isEmpty()) {
            item {
                if (!model.loaded && model.paired) CircularProgressIndicator(modifier = Modifier.size(32.dp))
                else Body(stringResource(R.string.reminders_empty))
            }
        }
        items(list.size, key = { list[it].id.ifBlank { "r$it" } }) { i ->
            val r = list[i]
            Button(
                onClick = {},
                modifier = Modifier.fillMaxWidth(),
                icon = { Glyph(R.drawable.ic_alarm) },
                label = { Text(r.text, maxLines = 3, overflow = TextOverflow.Ellipsis) },
                secondaryLabel = r.next?.let { { Text(When.short(it)) } },
                colors = androidx.wear.compose.material3.ButtonDefaults.filledTonalButtonColors(),
            )
        }
    }
}
