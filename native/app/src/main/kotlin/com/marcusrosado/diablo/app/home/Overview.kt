package com.marcusrosado.diablo.app.home

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.chat.AskRow
import com.marcusrosado.diablo.app.chat.AsksSheet
import com.marcusrosado.diablo.app.chat.rememberAsks
import com.marcusrosado.diablo.app.japanese.ORDER
import com.marcusrosado.diablo.app.japanese.ShadeBar
import com.marcusrosado.diablo.app.japanese.ink
import com.marcusrosado.diablo.app.japanese.rememberWords
import com.marcusrosado.diablo.app.meals.Against
import com.marcusrosado.diablo.app.meals.ink
import com.marcusrosado.diablo.app.meals.label
import com.marcusrosado.diablo.app.meals.rememberMeals
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.app.workout.Days
import com.marcusrosado.diablo.app.workout.rememberTraining
import com.marcusrosado.diablo.core.hub.Reminder
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.room.*
import java.time.Instant
import java.time.LocalDate
import kotlin.math.abs

@Composable
fun Overview(shown: Boolean, onOpen: (Place) -> Unit) {
    val edges = LocalEdges.current
    val asks = rememberAsks()
    val today = LocalDate.now()
    val sheet = LocalSheet.current
    BoxWithConstraints {
    val wide = maxWidth >= TWO_COLUMNS
    val needs: @Composable () -> Unit = {
        if (asks.isNotEmpty()) Card(Modifier.fillMaxWidth(), fill = Tint.attention.copy(alpha = 0.13f), gap = 16.dp) {
            AskRow(asks[0], Modifier.fillMaxWidth())
            if (asks.size > 1) Row(Modifier.fillMaxWidth().touch { sheet.open { close -> AsksSheet(close) } }.padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Say(S.Glance.more(asks.size - 1), Type.sub.strong.ink(Tint.attention), Modifier.weight(1f))
                Icon(Glyph.CHEVRON, tint = Tint.attention, size = 18.dp)
            }
        }
    }
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(start = 14.dp + edges.left, end = 14.dp + edges.right, top = 8.dp + edges.top, bottom = 18.dp + edges.bottom),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(Modifier.fillMaxWidth().padding(start = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            Say(dayTitle(today, today.minusYears(1)).substringBeforeLast(' '), Type.title, Modifier.weight(1f), lines = 1)
            IconButton(Glyph.SLIDERS, S.settings, tint = Tint.sub) { onOpen(Place.SETTINGS) }
        }
        if (wide) Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                needs()
                MealTile { onOpen(Place.MEALS) }
                ReminderTile()
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                TrainTile { onOpen(Place.WORKOUT) }
                LearnTile { onOpen(Place.JAPANESE) }
                WorkTile()
            }
        } else {
            needs()
            if (shown) {
                MealTile { onOpen(Place.MEALS) }
                TrainTile { onOpen(Place.WORKOUT) }
                LearnTile { onOpen(Place.JAPANESE) }
                ReminderTile()
                WorkTile()
            }
        }
    }
    }
}

@Composable
private fun Tile(glyph: Glyph, title: String, onClick: (() -> Unit)?, trailing: @Composable RowScope.() -> Unit = {}, content: @Composable ColumnScope.() -> Unit) {
    Card(Modifier.fillMaxWidth(), onClick = onClick, gap = 12.dp) {
        Row(Modifier.fillMaxWidth().heightIn(min = 24.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(9.dp)) {
            Icon(glyph, tint = Tint.sub, size = 19.dp)
            Say(title, Type.row.strong, Modifier.weight(1f), lines = 1)
            trailing()
        }
        content()
    }
}

@Composable
private fun MealTile(onClick: () -> Unit) {
    val today = dayAt(MEAL_ROLL)
    val log = rememberMeals(today, today)
    val day = log?.on(today)
    val gap = if (day?.known == true && day.burned != null) day.kcal!! - day.burned!!.kcal else null
    val side = gap?.let(::sideOf)
    val running = today == log?.today
    val usual = if (running) log?.let(::usualBurn)?.takeIf { it > (day?.burned?.kcal ?: Int.MAX_VALUE) } else null
    val calm = side == Side.EVEN || side == Side.SURPLUS && usual != null && day!!.kcal!! <= usual
    Tile(Glyph.CUTLERY, S.meals, onClick, trailing = {
        if (gap != null && side != null) {
            Say(thousands(abs(gap)), Type.number(20).ink(if (calm) Tint.text else side.ink))
            Say(S.Food.judged(if (running) S.Food.soFar(side.label) else side.label), Type.small.strong.quiet)
        }
    }) { if (log != null) Against(day?.kcal.takeIf { day?.known == true }, day?.nutrients.orEmpty(), day?.burned?.kcal, side.takeIf { !(calm && side == Side.SURPLUS) }, null, tall = 14.dp, usual = usual) }
}

@Composable
private fun TrainTile(onClick: () -> Unit) {
    val log = rememberTraining()
    val week = remember(log) { log?.let { it.between(it.today.minusDays(6), it.today) }.orEmpty() }
    val counts = remember(week) { setsBy(week) }
    Tile(Glyph.DUMBBELL, S.workout, onClick, trailing = {
        if (log != null) {
            Say("${counts.values.sum()}", Type.number(20))
            Say(S.Train.unit(counts.values.sum()), Type.small.strong.quiet)
        }
    }) {
        if (log != null) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            BodyMap(counts, Modifier.width(104.dp)) { onClick() }
            Box(Modifier.weight(1f)) { Days(week, log) }
        }
    }
}

@Composable
private fun LearnTile(onClick: () -> Unit) {
    val words = rememberWords(pick { it.practice })
    Tile(Glyph.TORII, S.japanese, onClick, trailing = {
        if (words != null) {
            Say("${words.words.size}", Type.number(20))
            Say(S.Learn.words.lowercase(), Type.small.strong.quiet)
        }
    }) {
        if (words != null && words.words.isNotEmpty()) {
            ShadeBar(words, 16.dp)
            Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                for (shade in ORDER) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Box(Modifier.size(9.dp).background(shade.ink, CircleShape))
                    Say("${words.of(shade).size}", Type.sub.strong.tabular)
                }
            }
        }
    }
}

private fun took(s: Double): String = when {
    s < 60 -> S.Glance.now
    s < 3_600 -> S.Glance.inTime("${(s / 60).toInt()} min")
    s < 86_400 -> S.Glance.inTime("${(s / 3_600).toInt()} h")
    else -> S.Glance.inTime("${(s / 86_400).toInt()} d")
}

@Composable
private fun ReminderTile() {
    val raw = room("reminders", "/v1/reminders", "reminders").data
    val now = rememberNow(30_000)
    val next = remember(raw) { raw?.objects("reminders").orEmpty().map(Reminder::from).mapNotNull { r -> r.due?.let { runCatching { Instant.parse(it).epochSecond.toDouble() }.getOrNull() }?.let { r.text to it } }.sortedBy { it.second } }
    if (raw == null) return
    Tile(Glyph.BELL, S.reminders, null) {
        if (next.isEmpty()) Say(S.Glance.nothing, Type.sub.quiet)
        for ((text, due) in next.take(4)) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            val left = ((due - now) / 86_400).coerceIn(0.0, 1.0).toFloat()
            Ring(1f - left, if (left < 0.08f) Tint.attention else Tint.listening, size = 24.dp, thick = 4.dp)
            Say(text, Type.body, Modifier.weight(1f), lines = 1)
            Say(took(due - now), Type.sub.quiet.tabular)
        }
    }
}

@Composable
private fun WorkTile() {
    val tasks = pick { it.tasks }.filter { it.state != "done" || it.seenAt == null }
    if (tasks.isEmpty()) return
    Tile(Glyph.BRIEFCASE, S.Glance.work, null) {
        for (t in tasks.take(5)) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            val ink = when (t.state) {
                "working", "running" -> Tint.thinking
                "failed" -> Tint.trouble
                "done" -> Tint.speaking
                "waiting" -> Tint.attention
                else -> Color(0xFF5A6473)
            }
            Box(Modifier.size(11.dp).background(ink, CircleShape))
            Column(Modifier.weight(1f)) {
                Say(t.title, Type.body.strong, lines = 1)
                (S.Glance.states[t.state] ?: t.step).takeIf { it.isNotEmpty() }?.let { Say(it, Type.small.quiet, lines = 1) }
            }
        }
    }
}
