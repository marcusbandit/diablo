package com.marcusrosado.diablo.app.workout

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.room.*

const val WEEKS = 12

@Composable
fun rememberTraining(): TrainLog? {
    val today = dayAt(TRAIN_ROLL)
    val since = mondayOf(today).minusWeeks(WEEKS - 1L)
    val raw = room("workout-days", "/v1/workout/days?since=$since&until=$today", "workout").data
    return remember(raw) { readTrainLog(raw) }
}

@Composable
fun rememberLogger(): Logger? {
    val raw = room("workout-panel", "/v1/sections/workout/panel", "workout").data
    return remember(raw) { readLogger(raw) }
}

@Composable
fun Workout(onBack: () -> Unit) {
    val log = rememberTraining()
    val logger = rememberLogger()
    val sheet = LocalSheet.current
    var group by remember { mutableStateOf<Group?>(null) }
    val open = { exercise: Exercise?, next: Next? -> sheet.open { close -> LogSheet(logger ?: return@open, exercise, next, close) } }
    RoomPage(
        S.workout, onBack,
        foot = { BigButton(S.Train.log, Modifier.fillMaxWidth(), enabled = logger != null, glyph = Glyph.PLUS) { open(null, null) } },
        first = {
            logger?.notice?.takeIf { it.isNotEmpty() }?.let { Say(it, Type.row.strong.ink(Tint.attention), Modifier.padding(horizontal = 6.dp)) }
            if (log == null) Waits() else Body(log, group) { group = if (group == it) null else it }
            if (logger != null) Today(logger) { next -> open(logger.exercise(next.exercise), next) }
        },
        second = {
            if (log != null && log.days.any { it.sets > 0 }) {
                Weeks(log, group)
                Climb(log, group)
            }
        },
    )
}

@Composable
private fun Body(log: TrainLog, group: Group?, onPick: (Group) -> Unit) {
    val week = remember(log) { log.between(log.today.minusDays(6), log.today) }
    val counts = remember(week) { setsBy(week) }
    val minutes = week.sumOf { d -> d.trainings.sumOf { it.minutes } }
    val total = if (group == null) counts.values.sum() else counts[group] ?: 0
    Card(Modifier.fillMaxWidth(), gap = 16.dp) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            BodyMap(counts, Modifier.weight(1.45f), group, onPick)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Say(S.Train.week, Type.small.strong.quiet)
                Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Fit("$total", Type.number(52), Modifier.weight(1f, fill = false))
                    Say(S.Train.unit(total), Type.sub.quiet, Modifier.padding(bottom = 9.dp))
                }
                Spacer(Modifier.height(8.dp))
                val most = counts.values.maxOrNull() ?: 0
                for (g in Group.entries) {
                    val n = counts[g] ?: 0
                    if (n == 0 && g.ordinal > Group.CORE.ordinal) continue
                    Column(Modifier.fillMaxWidth().touch(8.dp) { onPick(g) }.padding(vertical = 5.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        val quiet = group != null && g != group
                        Row {
                            Say(S.Train.groups.getValue(g), Type.sub.strong.ink(if (quiet) Tint.dim else Tint.text), Modifier.weight(1f), lines = 1)
                            Say("$n", Type.sub.strong.tabular.ink(if (quiet) Tint.dim else Tint.text))
                        }
                        Box(Modifier.fillMaxWidth().height(6.dp).clip(CircleShape).background(Tint.press)) {
                            Box(Modifier.fillMaxHeight().fillMaxWidth(if (most == 0) 0f else eased(n / most.toFloat())).background(if (quiet) g.ink.copy(alpha = 0.35f) else g.ink, CircleShape))
                        }
                    }
                }
                if (minutes > 0) Row(Modifier.fillMaxWidth().padding(top = 5.dp), horizontalArrangement = Arrangement.spacedBy(7.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(9.dp).background(Group.CARDIO.ink, CircleShape))
                    Say(S.Train.groups.getValue(Group.CARDIO), Type.sub.strong, Modifier.weight(1f), lines = 1)
                    Say(S.Train.minutes(minutes), Type.sub.strong.tabular)
                }
            }
        }
        Days(week, log)
    }
}

@Composable
fun Days(week: List<TrainDay>, log: TrainLog) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        for (day in daysFrom(log.today.minusDays(6), log.today)) {
            val done = week.firstOrNull { it.day == day }
            val by = done?.let { setsBy(listOf(it)) }.orEmpty()
            Column(Modifier.weight(1f).semantics { contentDescription = "${dayTitle(day, log.today)}, ${S.Train.count(done?.sets ?: 0)}" }, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Column(Modifier.fillMaxWidth().height(34.dp).clip(Shape.field).background(Tint.press), verticalArrangement = Arrangement.spacedBy(1.5.dp)) {
                    if (by.isEmpty() && !done?.trainings.isNullOrEmpty()) Box(Modifier.fillMaxSize().background(Group.CARDIO.ink))
                    for ((g, n) in by.toSortedMap()) Box(Modifier.fillMaxWidth().weight(n.toFloat()).background(g.ink))
                }
                Say(letterOf(day), if (day == log.today) Type.small.strong else Type.small.dim)
            }
        }
    }
}

@Composable
private fun Today(logger: Logger, onNext: (Next) -> Unit) {
    val plan = logger.plan
    if (logger.today.isEmpty() && logger.next.isEmpty() && plan == null) return
    Titled(plan?.let { if (it.rest) S.Train.rest else it.label } ?: S.Train.today) {
        if (plan != null && plan.hurting.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) { for (h in plan.hurting) com.marcusrosado.diablo.app.chat.Tag(h, Tint.trouble) }
        val along = rememberScrollState()
        val past = with(LocalDensity.current) { ((logger.today.size - 1).coerceAtLeast(0) * 158).dp.roundToPx() }
        LaunchedEffect(past, along.maxValue) { if (logger.next.isNotEmpty()) along.scrollTo(minOf(past, along.maxValue)) }
        Shelf(state = along) {
            for (d in logger.today.sortedBy { it.at }) Slot(d.at, d.name, d.sets, d.timed, logger.exercise(d.exercise)?.group ?: Group.OTHER, true, null)
            for (n in logger.next) Slot(n.at, n.name, List(n.sets) { n.reps }, n.timed, n.group, false) { onNext(n) }
        }
    }
}

@Composable
private fun Slot(at: String, name: String, sets: List<Int>, timed: Boolean, group: Group, done: Boolean, onClick: (() -> Unit)?) {
    val ink = group.ink
    Column(
        Modifier.width(148.dp).clip(Shape.control).background(if (done) ink.copy(alpha = 0.18f) else Color.Transparent).let { if (done) it else it.border(1.5.dp, ink.copy(alpha = 0.5f), Shape.control) }
            .clickable(enabled = onClick != null, role = Role.Button) { onClick?.invoke() }.padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Say(at, Type.small.quiet.tabular, Modifier.weight(1f))
            Icon(if (done) Glyph.CHECK else Glyph.PLUS, tint = ink, size = 18.dp, weight = 2.6f)
        }
        Say(name, Type.body.strong, Modifier.heightIn(min = 42.dp), lines = 2)
        Row(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.Bottom) {
            val most = sets.maxOrNull() ?: 1
            for (n in sets.take(5)) Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Box(Modifier.width(19.dp).height((26 * n / most.toFloat()).coerceAtLeast(4f).dp).clip(Shape.tick).let { if (done) it.background(ink) else it.background(ink.copy(alpha = 0.35f)) })
                Say("$n", Type.small.strong.tabular)
            }
            if (timed) Say("s", Type.small.quiet)
        }
    }
}

@Composable
private fun Weeks(log: TrainLog, group: Group?) {
    val weeks = remember(log) { weeksOf(log, WEEKS) }
    var pick by remember(weeks) { mutableIntStateOf(weeks.lastIndex) }
    val on = weeks[pick]
    Titled(S.Train.weeks, trailing = { Say(S.Train.weekOf(shortDate(on.monday)), Type.sub.quiet) }) {
        val shown = weeks.mapIndexed { i, w ->
            val parts = Group.entries.filter { group == null || it == group }.mapNotNull { g -> w.counts?.get(g)?.let { g.ink to it.toFloat() } }
            Stack(if (i == 0 || w.monday.dayOfMonth <= 7) shortMonth(w.monday) else "", parts, "${S.Train.weekOf(shortDate(w.monday))}, ${S.Train.count(w.total)}", faint = false)
        }
        Columns(shown, chosen = pick, thickest = 22.dp) { pick = it }
        Legend(Group.entries.filter { g -> (group == null || g == group) && weeks.any { (it.counts?.get(g) ?: 0) > 0 } }.map { Key(S.Train.groups.getValue(it), it.ink, "${on.counts?.get(it) ?: 0}") })
    }
}

@Composable
private fun Climb(log: TrainLog, group: Group?) {
    val all = remember(log, group) { practised(log.days).filter { (group == null || it.group == group) && it.days > 1 }.take(10) }
    if (all.isEmpty()) return
    var id by remember(all) { mutableStateOf(all.first().id) }
    val on = all.first { it.id == id }
    val points = remember(log, id) { progressOf(log.days, id).takeLast(24) }
    var pick by remember(points) { mutableIntStateOf(points.lastIndex) }
    val at = points[pick]
    val unit = if (on.timed) "s" else S.Train.reps.lowercase()
    Titled(S.Train.progress, trailing = { Say(shortDate(at.day), Type.sub.quiet) }) {
        Shelf(gap = 8.dp) {
            for (e in all) {
                val chosen = e.id == id
                Row(
                    Modifier.height(38.dp).clip(Shape.control).background(if (chosen) e.group.ink.copy(alpha = 0.26f) else Tint.press).clickable(role = Role.Tab) { id = e.id }.padding(horizontal = 14.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Box(Modifier.size(9.dp).background(e.group.ink, CircleShape))
                    Say(e.name, Type.sub.strong.ink(if (chosen) Tint.text else Tint.sub), lines = 1)
                }
            }
        }
        Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Say("${at.best}", Type.number(40))
            Say(unit, Type.sub.quiet, Modifier.padding(bottom = 6.dp))
            weight(at.kg, at.kind)?.let { Say(it, Type.sub.strong, Modifier.padding(bottom = 6.dp)) }
            Spacer(Modifier.weight(1f))
            val first = points.first()
            if (points.size > 1) {
                val by = at.best - first.best
                Say(S.Train.since(if (by > 0) "+$by" else "$by", shortDate(first.day)), Type.sub.strong.ink(if (by > 0) Tint.speaking else Tint.sub), Modifier.padding(bottom = 6.dp))
            }
        }
        Lines(points.map { Dot(shortDate(it.day), it.best.toFloat(), "${shortDate(it.day)}, ${it.best} $unit") }, on.group.ink, chosen = pick) { pick = it }
    }
}

fun weight(kg: Double?, kind: String): String? = kg?.takeIf { it > 0 }?.let { (if (kind == "added") "+" else if (kind == "assisted") "-" else "") + plainNumber(it) + " kg" }
