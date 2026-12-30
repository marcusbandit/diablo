package com.marcusrosado.diablo.app.workout

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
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
    Flow { for (e in found) Swatch(e.name, e.group.ink, false) { onPick(e) } }
}

private val EFFORT = mapOf("easy" to Tint.green, "normal" to Tint.yellow, "hard" to Tint.red)

@Composable
private fun Amounts(logger: Logger, exercise: Exercise, next: Next?, onOther: () -> Unit, close: () -> Unit) {
    val engine = LocalDiablo.current.engine
    val rooms = LocalDiablo.current.rooms
    val scope = rememberCoroutineScope()
    val start = remember(exercise.id) { suggest(logger.history[exercise.id], exercise.timed) }
    var each by remember { mutableStateOf(List((next?.sets ?: start.sets).coerceIn(1, 10)) { next?.reps ?: start.reps }) }
    var one by remember { mutableStateOf<Int?>(null) }
    var kg by remember { mutableStateOf(start.kg?.let(::plainNumber).orEmpty()) }
    var kind by remember { mutableStateOf(start.kind.ifEmpty { "total" }) }
    var effort by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var fault by remember { mutableStateOf<String?>(null) }
    val ink = exercise.group.ink
    Entries(listOf(Entry(exercise.name, lead = { Spot(ink, 14.dp) }, trail = { Icon(Glyph.CHEVRON, tint = Tint.dim) }, run = onOther)))
    val before = logger.history[exercise.id]?.firstOrNull()?.sets.orEmpty()
    if (before.isNotEmpty()) Say(S.Train.lastTime(before.joinToString(", ")), Type.sub.quiet)
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally)) {
        val top = maxOf(each.max(), before.maxOrNull() ?: 1).toFloat()
        each.forEachIndexed { i, n ->
            val on = one == null || one == i
            Column(
                Modifier.weight(1f, fill = false).widthIn(max = 52.dp).clip(Shape.field).background(if (one == i) Tint.press else Color.Transparent).selectable(one == i, role = Role.Button) { one = if (one == i) null else i }.semantics { contentDescription = S.Train.setNumber(i + 1) }.padding(vertical = 6.dp),
                horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Box(Modifier.fillMaxWidth().height(80.dp).padding(horizontal = 4.dp), contentAlignment = Alignment.BottomCenter) {
                    before.getOrNull(i)?.let { Box(Modifier.fillMaxWidth().fillMaxHeight((it / top).coerceIn(0.04f, 1f)).clip(Shape.tick).background(Tint.hisLine)) }
                    Box(Modifier.fillMaxWidth(0.62f).fillMaxHeight(eased((n / top).coerceIn(0.04f, 1f))).clip(Shape.tick).background(if (on) ink else ink.copy(alpha = 0.5f)))
                }
                Say("$n", Type.row.strong.tabular)
            }
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Count(S.Train.sets, each.size, 1..10, 1, Modifier.weight(1f)) { n ->
            each = List(n) { each.getOrElse(it) { each.last() } }
            one = null
        }
        val unit = if (exercise.timed) S.Train.seconds else S.Train.reps
        Count(one?.let { "${S.Train.setNumber(it + 1)}, ${unit.lowercase()}" } ?: unit, one?.let { each[it] } ?: each.max(), 1..600, if (exercise.timed) 5 else 1, Modifier.weight(1f)) { n ->
            val by = n - (one?.let { each[it] } ?: each.max())
            each = each.mapIndexed { i, r -> if (one == null || one == i) (r + by).coerceIn(1, 600) else r }
        }
    }
    Segments(S.Train.effort, effort, Modifier.fillMaxWidth(), lead = { Spot(EFFORT.getValue(it!!)) }) { effort = if (it == effort) null else it }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
        Field(kg, { t -> kg = t.filter { it.isDigit() || it == '.' || it == ',' }.take(6) }, S.Train.weight, Modifier.weight(1f), lines = 1, number = true, unit = "kg")
        if (kg.isNotEmpty()) Segments(S.Train.kinds, kind, Modifier.weight(1.7f)) { kind = it }
    }
    fault?.let { Say(it, Type.sub.ink(Tint.attention)) }
    BigButton(S.Train.log, Modifier.fillMaxWidth(), enabled = !busy, fill = ink, ink = Color(0xFF0E1013)) {
        busy = true
        fault = null
        scope.launch {
            val out = engine.act(setsAct(exercise, each, typed(kg), kind, effort), "workout")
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
    val go = { by: Int ->
        val to = (value + by * step).coerceIn(range)
        (to != value).also { if (it) onChange(to) }
    }
    Stepper(S.Train.fewer, S.Train.more, modifier, label = label, onStep = go) { Fit("$value", Type.number(36).copy(textAlign = TextAlign.Center), it) }
}
