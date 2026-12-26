package com.marcusrosado.diablo.app.workout

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.Field
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.engine.Said
import com.marcusrosado.diablo.core.room.*
import kotlinx.coroutines.launch

@Composable
fun ColumnScope.LogSheet(logger: Logger, first: Exercise?, next: Next?, close: () -> Unit) {
    var exercise by remember { mutableStateOf(first) }
    val on = exercise
    if (on == null) Pick(logger) { exercise = it } else key(on.id) { Amounts(logger, on, next.takeIf { it?.exercise == on.id }, { exercise = null }, close) }
}

@Composable
private fun Pick(logger: Logger, onPick: (Exercise) -> Unit) {
    var words by remember { mutableStateOf("") }
    val found = remember(words, logger) { if (words.isBlank()) logger.recent else searchExercises(logger.library, words, 16) }
    Field(words, { words = it }, S.Train.exercise, lines = 1)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (e in found) Row(
            Modifier.heightIn(min = 46.dp).clip(Shape.control).background(e.group.ink.copy(alpha = 0.2f)).clickable(role = Role.Button) { onPick(e) }.padding(horizontal = 16.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(Modifier.size(10.dp).background(e.group.ink, CircleShape))
            Say(e.name, Type.body.strong)
        }
    }
}

private val EFFORT = mapOf("easy" to Tint.green, "normal" to Tint.yellow, "hard" to Tint.red)

@Composable
private fun Amounts(logger: Logger, exercise: Exercise, next: Next?, onOther: () -> Unit, close: () -> Unit) {
    val engine = LocalDiablo.current.engine
    val rooms = LocalDiablo.current.rooms
    val scope = rememberCoroutineScope()
    val start = remember(exercise.id) { suggest(logger.history[exercise.id], exercise.timed) }
    var sets by remember { mutableIntStateOf(next?.sets ?: start.sets) }
    var reps by remember { mutableIntStateOf(next?.reps ?: start.reps) }
    var kg by remember { mutableStateOf(start.kg?.let(::plainNumber).orEmpty()) }
    var kind by remember { mutableStateOf(start.kind.ifEmpty { "total" }) }
    var effort by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var fault by remember { mutableStateOf<String?>(null) }
    val ink = exercise.group.ink
    Row(Modifier.fillMaxWidth().clip(Shape.field).clickable(role = Role.Button, onClick = onOther), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(Modifier.size(14.dp).background(ink, CircleShape))
        Say(exercise.name, Type.title, Modifier.weight(1f))
        Icon(Glyph.CHEVRON, tint = Tint.dim)
    }
    Row(Modifier.fillMaxWidth().height(92.dp), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally), verticalAlignment = Alignment.Bottom) {
        val before = logger.history[exercise.id]?.firstOrNull()?.sets.orEmpty()
        val top = maxOf(reps, before.maxOrNull() ?: 1).toFloat()
        for (i in 0 until maxOf(sets, before.size).coerceAtMost(10)) Box(Modifier.weight(1f, fill = false).widthIn(max = 44.dp).fillMaxHeight(), contentAlignment = Alignment.BottomCenter) {
            before.getOrNull(i)?.let { Box(Modifier.fillMaxWidth().fillMaxHeight((it / top).coerceIn(0.04f, 1f)).clip(Shape.tick).background(Tint.press)) }
            if (i < sets) Box(Modifier.fillMaxWidth(0.62f).fillMaxHeight(eased((reps / top).coerceIn(0.04f, 1f))).clip(Shape.tick).background(ink))
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Count(S.Train.sets, sets, 1..10, 1, Modifier.weight(1f)) { sets = it }
        Count(if (exercise.timed) S.Train.seconds else S.Train.reps, reps, 1..600, if (exercise.timed) 5 else 1, Modifier.weight(1f)) { reps = it }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((id, label) in S.Train.effort) {
            val on = effort == id
            val tint = EFFORT.getValue(id)
            Row(
                Modifier.weight(1f).height(48.dp).clip(Shape.control).background(if (on) tint.copy(alpha = 0.28f) else Tint.raised).clickable(role = Role.RadioButton) { effort = if (on) null else id },
                horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally), verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(Modifier.size(10.dp).background(tint, CircleShape))
                Say(label, Type.body.strong.ink(if (on) Tint.text else Tint.sub))
            }
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
        Field(kg, { t -> kg = t.filter { it.isDigit() || it == '.' || it == ',' }.take(6) }, S.Train.weight, Modifier.weight(1f), lines = 1) { Say("kg", Type.sub.quiet, Modifier.padding(end = 12.dp)) }
        if (kg.isNotEmpty()) Segments(S.Train.kinds, kind, Modifier.weight(1.7f)) { kind = it }
    }
    fault?.let { Say(it, Type.sub.ink(Tint.attention)) }
    BigButton(S.Train.log, Modifier.fillMaxWidth(), enabled = !busy, fill = ink, ink = Color(0xFF0E1013)) {
        busy = true
        fault = null
        scope.launch {
            val out = engine.act(setsAct(exercise, sets, reps, typed(kg), kind, effort), "workout")
            busy = false
            if (out is Said.No) fault = out.why.ifEmpty { S.offline } else {
                close()
                rooms.again("workout")
            }
        }
    }
}

@Composable
fun Count(label: String, value: Int, range: IntRange, step: Int, modifier: Modifier = Modifier, onChange: (Int) -> Unit) {
    val haptic = LocalHapticFeedback.current
    val go = { by: Int ->
        val to = (value + by).coerceIn(range)
        if (to != value) {
            haptic.performHapticFeedback(HapticFeedbackType.SegmentTick)
            onChange(to)
        }
    }
    Column(modifier.clip(Shape.card).background(Tint.raised).padding(vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Say(label, Type.small.strong.quiet)
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(Glyph.MINUS, S.Train.fewer) { go(-step) }
            Fit("$value", Type.number(36).copy(textAlign = TextAlign.Center), Modifier.weight(1f))
            IconButton(Glyph.PLUS, S.Train.more) { go(step) }
        }
    }
}
