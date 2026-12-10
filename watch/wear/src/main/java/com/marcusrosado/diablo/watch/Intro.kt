package com.marcusrosado.diablo.watch

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import com.marcusrosado.diablo.watch.FaceRig.Mood

private const val PAGES = 4

/**
 * First launch, on his face like the rest of the app: what he is for, connecting (no typing),
 * the microphone, then ready. Every step can be skipped; back steps back a page and leaves from
 * the first. Opened again from Settings it has a close pill from its first page.
 */
@Composable
fun Intro(model: WatchModel, again: Boolean, onDone: () -> Unit) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    BackHandler(enabled = page > 0) { page -= 1 }
    val next = { if (page < PAGES - 1) page += 1 else onDone() }
    when (page) {
        0 -> HelloPage(model, again, next, onDone)
        1 -> if (model.paired) ConnectedPage(model, next) else Connect(model, onDone = next, skip = next)
        2 -> MicPage(model, next)
        else -> ReadyPage(model, onDone)
    }
}

@Composable
private fun HelloPage(model: WatchModel, again: Boolean, next: () -> Unit, close: () -> Unit) {
    FaceStage(
        mood = Mood.Resting,
        still = model.ambient,
        raised = true,
        words = { StageWords(stringResource(R.string.intro_hello_title), Ink.text, lines = 2, big = true) },
        action = {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (again) StagePill(stringResource(R.string.close), onClick = close)
                StagePill(stringResource(R.string.next), fill = Ink.diablo, ink = Ink.onDiablo, onClick = next)
            }
        },
    )
}

@Composable
private fun ConnectedPage(model: WatchModel, next: () -> Unit) {
    FaceStage(
        mood = Mood.Delighted,
        still = model.ambient,
        raised = true,
        words = { StageWords(stringResource(R.string.connect_done), Ink.speaking, lines = 2, big = true) },
        action = { StagePill(stringResource(R.string.next), fill = Ink.diablo, ink = Ink.onDiablo, onClick = next) },
    )
}

@Composable
private fun MicPage(model: WatchModel, next: () -> Unit) {
    val context = LocalContext.current
    var allowed by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
    }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        allowed = granted
        if (granted) next()
    }
    FaceStage(
        mood = if (allowed) Mood.Delighted else Mood.Listening,
        still = model.ambient,
        raised = true,
        words = {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                StageWords(stringResource(if (allowed) R.string.intro_mic_done else R.string.intro_mic_title), Ink.text, lines = 2, big = true)
            }
        },
        action = {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (allowed) {
                    StagePill(stringResource(R.string.next), fill = Ink.diablo, ink = Ink.onDiablo, onClick = next)
                } else {
                    StagePill(stringResource(R.string.skip), onClick = next)
                    StagePill(stringResource(R.string.intro_mic_allow), R.drawable.ic_mic, fill = Ink.diablo, ink = Ink.onDiablo) {
                        ask.launch(Manifest.permission.RECORD_AUDIO)
                    }
                }
            }
        },
    )
}

@Composable
private fun ReadyPage(model: WatchModel, done: () -> Unit) {
    FaceStage(
        mood = Mood.Delighted,
        still = model.ambient,
        raised = true,
        words = {
            StageWords(
                stringResource(if (model.paired) R.string.intro_ready_body else R.string.intro_ready_unpaired),
                Ink.text,
                lines = 3,
            )
        },
        action = { StagePill(stringResource(R.string.done), fill = Ink.diablo, ink = Ink.onDiablo, onClick = done) },
    )
}
