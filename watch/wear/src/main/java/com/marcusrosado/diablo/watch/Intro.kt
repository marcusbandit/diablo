package com.marcusrosado.diablo.watch

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.wear.compose.foundation.lazy.TransformingLazyColumnScope
import androidx.wear.compose.material3.Button
import androidx.wear.compose.material3.ButtonDefaults
import androidx.wear.compose.material3.CircularProgressIndicator
import androidx.wear.compose.material3.EdgeButton
import androidx.wear.compose.material3.MaterialTheme
import androidx.wear.compose.material3.OutlinedButton
import androidx.wear.compose.material3.Text

private const val PAGES = 4

/**
 * First launch: what he is for, pairing, the microphone, then ready. Every step can be skipped;
 * back steps back a page and leaves from the first. Opened again from Settings it has a close
 * button from its first page.
 */
@Composable
fun Intro(model: WatchModel, again: Boolean, onDone: () -> Unit) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    BackHandler(enabled = page > 0) { page -= 1 }
    val next = { if (page < PAGES - 1) page += 1 else onDone() }
    when (page) {
        0 -> HelloPage(again, next, onDone)
        1 -> PairPage(model, next)
        2 -> MicPage(next)
        else -> ReadyPage(model, onDone)
    }
}

@Composable
private fun NextButton(label: String, onClick: () -> Unit) {
    EdgeButton(onClick = onClick) { Text(label) }
}

@Composable
private fun Feature(icon: Int, text: String) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Glyph(icon, size = 18.dp)
        Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurface)
    }
}

@Composable
private fun HelloPage(again: Boolean, next: () -> Unit, close: () -> Unit) {
    ListScreen(edge = { NextButton(stringResource(R.string.next), next) }) {
        item { Face(56.dp) }
        item { Title(stringResource(R.string.intro_hello_title)) }
        item { Feature(R.drawable.ic_mic, stringResource(R.string.intro_hello_talk)) }
        item { Feature(R.drawable.ic_chat, stringResource(R.string.intro_hello_read)) }
        item { Feature(R.drawable.ic_ask, stringResource(R.string.intro_hello_answer)) }
        if (again) {
            item {
                OutlinedButton(onClick = close, modifier = Modifier.fillMaxWidth()) { Text(stringResource(R.string.close)) }
            }
        }
    }
}

@Composable
private fun PairPage(model: WatchModel, next: () -> Unit) {
    val enter = rememberTextInput(stringResource(R.string.pair_code_label)) { model.pair(it) }
    val label = if (model.paired) R.string.next else R.string.skip
    ListScreen(edge = { NextButton(stringResource(label), next) }) {
        pairItems(model, enter)
    }
}

/** The pairing steps, shared by the intro and the pairing screen in Settings. */
fun TransformingLazyColumnScope.pairItems(model: WatchModel, enter: () -> Unit) {
    item { Title(stringResource(R.string.intro_pair_title)) }
    if (model.paired) {
        item {
            Button(
                onClick = {},
                enabled = true,
                modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.filledTonalButtonColors(),
                icon = { Glyph(R.drawable.ic_check) },
                label = { Text(stringResource(R.string.pair_done)) },
                secondaryLabel = { Text(model.hub.store.deviceName) },
            )
        }
        return
    }
    item { Body(stringResource(R.string.intro_pair_body)) }
    item { Body(stringResource(R.string.intro_pair_cost), color = MaterialTheme.colorScheme.outline) }
    item {
        val working = model.pairing is WatchModel.PairState.Working
        Button(
            onClick = enter,
            enabled = !working,
            modifier = Modifier.fillMaxWidth(),
            icon = { if (working) CircularProgressIndicator(modifier = Modifier.size(24.dp)) else Glyph(R.drawable.ic_keyboard) },
            label = { Text(stringResource(if (working) R.string.pair_working else R.string.pair_enter)) },
        )
    }
    val failed = model.pairing as? WatchModel.PairState.Failed
    if (failed != null) {
        item {
            val words = when {
                failed.locked -> R.string.pair_locked
                failed.badCode -> R.string.pair_bad_code
                failed.problem == Problem.Away -> R.string.pair_away
                else -> R.string.pair_failed
            }
            Body(stringResource(words), color = Ink.trouble)
        }
    }
}

@Composable
private fun MicPage(next: () -> Unit) {
    val context = LocalContext.current
    var allowed by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
    }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        allowed = granted
        if (granted) next()
    }
    ListScreen(edge = { NextButton(stringResource(if (allowed) R.string.next else R.string.skip), next) }) {
        item { Title(stringResource(R.string.intro_mic_title)) }
        item { Body(stringResource(R.string.intro_mic_body)) }
        item {
            Button(
                onClick = { if (!allowed) ask.launch(Manifest.permission.RECORD_AUDIO) },
                modifier = Modifier.fillMaxWidth(),
                colors = if (allowed) ButtonDefaults.filledTonalButtonColors() else ButtonDefaults.buttonColors(),
                icon = { Glyph(if (allowed) R.drawable.ic_check else R.drawable.ic_mic) },
                label = { Text(stringResource(if (allowed) R.string.intro_mic_done else R.string.intro_mic_allow)) },
            )
        }
    }
}

@Composable
private fun ReadyPage(model: WatchModel, done: () -> Unit) {
    ListScreen(edge = { NextButton(stringResource(R.string.done), done) }) {
        item { Face(56.dp) }
        item { Title(stringResource(R.string.intro_ready_title)) }
        item { Body(stringResource(if (model.paired) R.string.intro_ready_body else R.string.intro_ready_unpaired)) }
    }
}
