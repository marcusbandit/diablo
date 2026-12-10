package com.marcusrosado.diablo.watch

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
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
import androidx.wear.compose.material3.Text

@Composable
fun Home(model: WatchModel, onTalk: () -> Unit, open: (String) -> Unit) {
    ListScreen(edge = {
        EdgeButton(onClick = onTalk, buttonSize = EdgeButtonSize.Medium) {
            Glyph(R.drawable.ic_mic, stringResource(R.string.home_talk))
        }
    }) {
        item { Face(40.dp) }
        if (!model.paired) {
            item {
                Button(
                    onClick = { open(Routes.PAIR) },
                    modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.tertiaryContainer,
                        contentColor = MaterialTheme.colorScheme.onTertiaryContainer,
                    ),
                    icon = { Glyph(R.drawable.ic_link) },
                    label = { Text(stringResource(R.string.home_not_paired)) },
                )
            }
        } else if (model.away) {
            item { Body(stringResource(R.string.home_away), color = Ink.trouble) }
        }
        if (model.asks.isNotEmpty()) {
            item { ListHeader { Text(stringResource(R.string.home_waiting)) } }
            val asks = model.asks
            items(asks.size, key = { asks[it].id }) { i ->
                val ask = asks[i]
                Button(
                    onClick = { open(Routes.ask(ask.id)) },
                    modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.tertiary,
                        contentColor = MaterialTheme.colorScheme.onTertiary,
                        secondaryContentColor = MaterialTheme.colorScheme.onTertiary,
                        iconColor = MaterialTheme.colorScheme.onTertiary,
                    ),
                    icon = { Glyph(R.drawable.ic_ask) },
                    label = { Text(ask.header.ifBlank { ask.question }, maxLines = 2, overflow = TextOverflow.Ellipsis) },
                    secondaryLabel = if (ask.header.isNotBlank()) {
                        { Text(ask.question, maxLines = 2, overflow = TextOverflow.Ellipsis) }
                    } else null,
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
