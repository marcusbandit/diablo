package com.marcusrosado.diablo.watch

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.currentStateAsState
import com.marcusrosado.diablo.watch.FaceRig.Mood
import com.marcusrosado.diablo.watch.WatchModel.Fail
import com.marcusrosado.diablo.watch.WatchModel.Link
import kotlinx.coroutines.delay

/**
 * Connecting this watch, with no typing: it starts on its own, says what it is doing at each
 * step on his face, and offers Retry when it fails. The phone app hands over a pairing link
 * when it is in reach; otherwise the watch shows a number for Marcus to approve on his phone or
 * desktop. Connected, it moves on by itself.
 */
@Composable
fun Connect(model: WatchModel, onDone: () -> Unit, skip: (() -> Unit)? = null) {
    val resumed = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle.currentStateAsState().value
        .isAtLeast(androidx.lifecycle.Lifecycle.State.STARTED)
    LaunchedEffect(resumed) {
        if (resumed && !model.paired && model.link == Link.Idle) model.connect()
    }
    DisposableEffect(Unit) { onDispose { if (model.link !is Link.Connected) model.stopConnecting() } }
    val link = if (model.paired && model.link == Link.Idle) Link.Connected else model.link
    LaunchedEffect(link) {
        if (link == Link.Connected) {
            delay(1_600)
            onDone()
        }
    }
    val mood = when (link) {
        Link.Idle, Link.Looking, is Link.Asking -> Mood.Listening
        Link.Joining -> Mood.Thinking
        Link.Connected -> Mood.Delighted
        is Link.Failed -> Mood.Sorry
    }
    val failed = link as? Link.Failed
    FaceStage(
        mood = mood,
        still = model.ambient,
        raised = true,
        words = {
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp)) {
                when (link) {
                    Link.Idle, Link.Looking -> StageWords(stringResource(R.string.connect_looking), Ink.text, lines = 2)
                    Link.Joining -> StageWords(stringResource(R.string.connect_joining), Ink.text, lines = 2)
                    is Link.Asking -> {
                        StageNumber(link.match, Ink.attention)
                        StageWords(stringResource(R.string.connect_approve), Ink.sub, lines = 1)
                    }
                    Link.Connected -> StageWords(stringResource(R.string.connect_done), Ink.speaking, lines = 2, big = true)
                    is Link.Failed -> StageWords(stringResource(failWords(link.why)), Ink.trouble, lines = 3)
                }
            }
        },
        action = when {
            failed != null -> {
                { StagePill(stringResource(R.string.connect_retry), R.drawable.ic_link, fill = Ink.diablo, ink = Ink.onDiablo) { model.connect() } }
            }
            skip != null && link != Link.Connected -> {
                { StagePill(stringResource(R.string.skip), onClick = skip) }
            }
            else -> null
        },
        modifier = Modifier.fillMaxWidth(),
    )
}

private fun failWords(why: Fail): Int = when (why) {
    Fail.Away -> R.string.connect_away
    Fail.Denied -> R.string.connect_denied
    Fail.Expired -> R.string.connect_expired
    Fail.Busy -> R.string.connect_busy
    Fail.Other -> R.string.connect_failed
}
