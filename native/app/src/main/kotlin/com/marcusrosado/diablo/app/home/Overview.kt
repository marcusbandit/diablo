package com.marcusrosado.diablo.app.home

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.chat.AskCard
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
import com.marcusrosado.diablo.app.calendar.CalendarTile
import com.marcusrosado.diablo.app.groceries.GroceryTile
import com.marcusrosado.diablo.app.reminders.ReminderTile
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.app.workout.Days
import com.marcusrosado.diablo.app.workout.rememberTraining
import com.marcusrosado.diablo.core.room.*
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
        if (asks.isNotEmpty()) AskCard(asks[0]) {
            if (asks.size > 1) Entries(listOf(Entry(S.Glance.more(asks.size - 1), ink = Tint.attention, trail = { Icon(Glyph.CHEVRON, tint = Tint.attention, size = 18.dp) }) { sheet.open { close -> AsksSheet(close) } }), flat = true)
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
                ReminderTile { onOpen(Place.REMINDERS) }
                CalendarTile { onOpen(Place.CALENDAR) }
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                TrainTile { onOpen(Place.WORKOUT) }
                LearnTile { onOpen(Place.JAPANESE) }
                GroceryTile { onOpen(Place.GROCERIES) }
                WorkTile()
            }
        } else {
            needs()
            if (shown) {
                MealTile { onOpen(Place.MEALS) }
                TrainTile { onOpen(Place.WORKOUT) }
                LearnTile { onOpen(Place.JAPANESE) }
                ReminderTile { onOpen(Place.REMINDERS) }
                CalendarTile { onOpen(Place.CALENDAR) }
                GroceryTile { onOpen(Place.GROCERIES) }
                WorkTile()
            }
        }
    }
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
        if (gap != null && side != null) Figure(thousands(abs(gap)), S.Food.judged(if (running) S.Food.soFar(side.label) else side.label), size = 20, ink = if (calm) Tint.text else side.ink)
    }) { if (log != null) Against(day?.kcal.takeIf { day?.known == true }, day?.nutrients.orEmpty(), day?.burned?.kcal, side.takeIf { !(calm && side == Side.SURPLUS) }, null, tall = 14.dp, usual = usual) }
}

@Composable
private fun TrainTile(onClick: () -> Unit) {
    val log = rememberTraining()
    val week = remember(log) { log?.let { it.between(it.today.minusDays(6), it.today) }.orEmpty() }
    val counts = remember(week) { setsBy(week) }
    Tile(Glyph.DUMBBELL, S.workout, onClick, trailing = {
        if (log != null) Figure("${counts.values.sum()}", S.Train.unit(counts.values.sum()), size = 20)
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
    Tile(Glyph.KANA, S.japanese, onClick, trailing = {
        if (words != null) Figure("${words.words.size}", S.Learn.words.lowercase(), size = 20)
    }) {
        if (words != null && words.words.isNotEmpty()) {
            ShadeBar(words, 16.dp)
            Legend(ORDER.map { Key("", it.ink, "${words.of(it).size}") })
        }
    }
}

@Composable
private fun WorkTile() {
    val tasks = pick { it.tasks }.filter { it.state != "done" || it.seenAt == null }
    if (tasks.isEmpty()) return
    Tile(Glyph.BRIEFCASE, S.Glance.work, null) {
        Entries(tasks.take(5).map { t ->
            val ink = when (t.state) {
                "working", "running" -> Tint.thinking
                "failed" -> Tint.trouble
                "done" -> Tint.speaking
                "waiting" -> Tint.attention
                else -> Tint.resting
            }
            Entry(t.title, S.Glance.states[t.state] ?: t.step, key = t.id, lines = 1, lead = { Spot(ink, 11.dp) })
        }, flat = true)
    }
}
