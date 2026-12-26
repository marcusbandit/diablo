package com.marcusrosado.diablo.app.chat

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.Row as Placed
import com.marcusrosado.diablo.core.chat.Sender
import com.marcusrosado.diablo.core.chat.Words
import com.marcusrosado.diablo.core.chat.dayLabel
import com.marcusrosado.diablo.core.chat.headTime
import com.marcusrosado.diablo.core.chat.linkOf
import com.marcusrosado.diablo.core.chat.steady
import com.marcusrosado.diablo.core.chat.stepWords
import com.marcusrosado.diablo.core.chat.stepsLine
import com.marcusrosado.diablo.core.engine.Link
import com.marcusrosado.diablo.core.engine.Shown
import com.marcusrosado.diablo.core.engine.ShownState
import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.hub.NO_WORDS
import com.marcusrosado.diablo.core.hub.ReplyLink
import com.marcusrosado.diablo.core.hub.TurnNote
import com.marcusrosado.diablo.core.hub.TurnStep
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.objects
import kotlinx.coroutines.launch

fun inkOf(who: String?) = if (who == "milim") Tint.milim else Tint.diablo

data class Doer(
    val section: String,
    val onHold: (Shown) -> Unit,
    val onReply: (Shown) -> Unit,
    val onQuote: (Long) -> Unit,
    val onPicture: (Attached) -> Unit,
)

@Composable
fun Divider(text: String, fresh: Boolean) {
    Row(Modifier.fillMaxWidth().padding(top = 24.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.weight(1f).height(1.dp).background(if (fresh) Tint.attention.copy(alpha = 0.6f) else Tint.line))
        Say(text, Type.small.strong.ink(if (fresh) Tint.attention else Tint.dim))
        Box(Modifier.weight(1f).height(1.dp).background(if (fresh) Tint.attention.copy(alpha = 0.6f) else Tint.line))
    }
}

@Composable
fun Line(line: Shown, at: Placed, receipt: Boolean, now: Double, focused: Boolean, doer: Doer, modifier: Modifier = Modifier) {
    val scope = rememberCoroutineScope()
    val haptic = LocalHapticFeedback.current
    val slide = remember { Animatable(0f) }
    val reach = with(LocalDensity.current) { 64.dp.toPx() }
    var over by remember { mutableStateOf(false) }
    val replies = line.id != null && at.sender != Sender.SYSTEM
    Column(modifier.fillMaxWidth()) {
        if (at.day != null) Divider(dayLabel(at.day!!, now), false)
        if (at.unread) Divider(S.Chat.fresh, true)
        Box(
            Modifier.fillMaxWidth().padding(top = if (at.head || at.sender == Sender.SYSTEM) 22.dp else 6.dp).draggable(
                rememberDraggableState { by ->
                    val next = (slide.value + by * 0.6f).coerceIn(0f, reach * 1.3f)
                    if (next >= reach && !over) {
                        over = true
                        haptic.performHapticFeedback(HapticFeedbackType.GestureThresholdActivate)
                    } else if (next < reach) over = false
                    scope.launch { slide.snapTo(next) }
                },
                Orientation.Horizontal, enabled = replies,
                onDragStopped = {
                    if (over) doer.onReply(line)
                    over = false
                    slide.animateTo(0f)
                },
            ),
        ) {
            if (slide.value > 1f) Box(
                Modifier.align(Alignment.CenterStart).size(34.dp).graphicsLayer {
                    alpha = (slide.value / reach).coerceIn(0f, 1f)
                    scaleX = 0.6f + 0.4f * alpha
                    scaleY = scaleX
                }.background(Tint.raised, CircleShape),
                contentAlignment = Alignment.Center,
            ) { Icon(Glyph.REPLY, tint = if (over) Tint.text else Tint.dim, size = 18.dp) }
            Box(
                Modifier.fillMaxWidth().offset { IntOffset(slide.value.toInt(), 0) }
                    .combinedClickable(interactionSource = null, indication = null, onLongClick = {
                        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                        doer.onHold(line)
                    }, onClick = {}),
            ) {
                when (at.sender) {
                    Sender.YOU -> Mine(line, at, receipt, now, focused, doer)
                    Sender.SYSTEM -> Say(line.text, Type.small.dim.copy(textAlign = TextAlign.Center), Modifier.fillMaxWidth())
                    else -> His(line, at, now, focused, doer)
                }
            }
        }
    }
}

@Composable
private fun Mine(line: Shown, at: Placed, receipt: Boolean, now: Double, focused: Boolean, doer: Doer) {
    val failed = line.state == ShownState.FAILED
    val waits = line.state == ShownState.QUEUED || line.state == ShownState.SENDING
    val said = if (line.files.isNotEmpty() && line.text == NO_WORDS) "" else line.text
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val most = maxWidth * 0.84f
        Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(Modifier.widthIn(max = most), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (failed) Icon(Glyph.ALERT, tint = Tint.attention)
                Column(
                    Modifier.weight(1f, fill = false).graphicsLayer { alpha = if (waits) 0.6f else 1f }.clip(Shape.bubble)
                        .background(if (failed) Tint.bg else if (focused) Tint.hisLine else Tint.mine)
                        .let { if (failed) it.border(1.5.dp, Tint.attention, Shape.bubble) else it }.padding(horizontal = 16.dp, vertical = 11.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    linkOf(line.meta)?.let { Quote(it, Modifier.clickable { doer.onQuote(it.id) }) }
                    for (f in line.files) if (f.picture) Picture(f, Modifier.widthIn(max = 280.dp), doer.onPicture) else Papers(f)
                    if (said.isNotEmpty()) Text(said, style = Type.chat)
                }
            }
            val id = line.clientId
            if (id != null && (failed || line.state == ShownState.QUEUED)) Waits(line, failed, id)
            if (receipt) Say(S.Chat.receipt, Type.small.quiet)
        }
    }
}

@Composable
private fun Waits(line: Shown, failed: Boolean, id: String) {
    val engine = LocalDiablo.current.engine
    val offline = pick { it.link != Link.ONLINE }
    val why = if (failed) line.error ?: S.Chat.notSent else if (offline || line.held) S.Chat.waiting else S.Chat.queued
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        Say(why, Type.small.strong.ink(if (failed) Tint.attention else Tint.dim))
        IconButton(Glyph.AGAIN, S.retry, size = 40.dp, icon = 17.dp, tint = Tint.sub) { engine.retry(id) }
        IconButton(Glyph.TRASH, S.remove, size = 40.dp, icon = 17.dp, tint = Tint.sub) { engine.discard(id) }
    }
}

@Composable
fun Papers(file: Attached, modifier: Modifier = Modifier) {
    val diablo = LocalDiablo.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var fault by remember { mutableStateOf<String?>(null) }
    Row(
        modifier.clip(Shape.field).background(Tint.raised).clickable(role = Role.Button) {
            scope.launch {
                val at = diablo.engine.file(file)
                fault = if (at == null) S.offline else if (!openFile(context, at, file.mediaType)) S.Attach.noApp else null
            }
        }.padding(12.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(Glyph.FILE, tint = Tint.sub, size = 20.dp)
        Column(Modifier.weight(1f, fill = false)) {
            Say(file.name, Type.sub.strong, lines = 1)
            Say(fault ?: size(file.size), Type.small.dim, lines = 1)
        }
    }
}

fun size(bytes: Long): String = when {
    bytes >= 1024 * 1024 -> "${(bytes * 10 / (1024 * 1024)) / 10.0} MB"
    bytes >= 1024 -> "${bytes / 1024} KB"
    else -> "$bytes B"
}

@Composable
fun Quote(link: ReplyLink, modifier: Modifier = Modifier, onClose: (() -> Unit)? = null) {
    val mine = link.speaker != "diablo" && link.speaker != "milim"
    val ink = if (mine) Tint.sub else inkOf(link.speaker)
    Row(modifier.height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.width(3.dp).fillMaxHeight().background(ink, CircleShape))
        Column(Modifier.weight(1f, fill = onClose != null)) {
            Say(if (mine) Words.YOU else Words.name(link.speaker), Type.small.strong.ink(ink), lines = 1)
            Say(link.excerpt, Type.sub.quiet, lines = 2)
        }
        if (onClose != null) IconButton(Glyph.CLOSE, S.Chat.cancelReply, size = 40.dp, icon = 18.dp, tint = Tint.sub, onClick = onClose)
    }
}

private sealed interface Work {
    data class Step(val words: String) : Work
    data class Note(val text: String) : Work
}

private fun workOf(steps: List<TurnStep>, notes: List<TurnNote>): List<Work> = buildList {
    for (i in 0..steps.size) {
        for (n in notes) if (n.after == i || (i == steps.size && n.after > i)) add(Work.Note(n.text))
        steps.getOrNull(i)?.let { s -> add(Work.Step((s.tool.ifEmpty { null } ?: stepWords(s.step)).replaceFirstChar(Char::uppercase))) }
    }
}

@Composable
private fun Works(work: List<Work>) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (w in work) when (w) {
            is Work.Note -> Text(w.text, style = Type.sub.quiet)
            is Work.Step -> Row(horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(6.dp).background(Tint.thinking, CircleShape))
                Say(w.words, Type.sub.dim, lines = 1)
            }
        }
    }
}

@Composable
private fun Did(line: Shown) {
    val steps = line.live?.steps ?: line.meta?.get("steps").list.mapNotNull(TurnStep::from)
    val notes = line.live?.notes ?: line.meta?.get("notes").objects.map(TurnNote::from)
    val words = stepsLine(line.live?.let { live -> jsonOf("steps" to live.steps.map { mapOf("step" to it.step, "tool" to it.tool) }) } ?: line.meta) ?: return
    var open by remember { mutableStateOf(false) }
    Column {
        Row(
            Modifier.clip(Shape.field).clickable(enabled = notes.isNotEmpty(), role = Role.Button) { open = !open }.padding(vertical = 3.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically,
        ) {
            Say(words, Type.sub.dim, Modifier.weight(1f, fill = false), lines = if (open) 6 else 2)
            if (notes.isNotEmpty()) Icon(Glyph.CHEVRON, Modifier.graphicsLayer { rotationZ = if (open) 90f else 0f }, tint = Tint.dim, size = 14.dp)
        }
        AnimatedVisibility(open) { Box(Modifier.padding(top = 8.dp)) { Works(workOf(steps, notes)) } }
    }
}

fun Modifier.stripe(ink: androidx.compose.ui.graphics.Color) = drawBehind {
    val w = 3.dp.toPx()
    drawRoundRect(ink, Offset.Zero, Size(w, size.height), CornerRadius(w / 2))
}.padding(start = 15.dp)

@Composable
private fun His(line: Shown, at: Placed, now: Double, focused: Boolean, doer: Doer) {
    val who = if (at.sender == Sender.MILIM) "milim" else "diablo"
    val blocks = remember(line.objects) { drawn(line.objects) }
    val said = line.text.isNotBlank() && !carriesMail(blocks)
    Column(Modifier.fillMaxWidth().clip(Shape.field).background(if (focused) Tint.raised else Tint.bg).stripe(inkOf(who)), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (at.head) Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Say(Words.name(who), Type.sub.strong.ink(inkOf(who)))
            Say(headTime(line.ts, now), Type.small.dim.tabular)
        }
        Did(line)
        if (said) Markdown(if (line.state == ShownState.LIVE) steady(line.text) else line.text)
        blocks.forEach { Block(it, doer.section, doer.onPicture) }
    }
}

@Composable
fun Working(words: String, line: Shown?, who: String?, modifier: Modifier = Modifier) {
    val work = line?.live?.let { workOf(it.steps, it.notes) }.orEmpty().takeLast(4)
    Column(modifier.fillMaxWidth().padding(top = 22.dp).stripe(inkOf(who)), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(Modifier.semantics(mergeDescendants = true) { contentDescription = words }, horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Dots(Tint.thinking)
            Say(words, Type.sub.strong.quiet.tabular, lines = 1)
        }
        if (work.size > 1 || work.any { it is Work.Note }) Works(work)
    }
}

