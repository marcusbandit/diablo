package com.marcusrosado.diablo.app.reminders

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.AskCard
import com.marcusrosado.diablo.app.chat.TalkFoot
import com.marcusrosado.diablo.app.chat.rememberAsks
import com.marcusrosado.diablo.app.home.Place
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.Doing
import com.marcusrosado.diablo.core.engine.Said
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.room.Coming
import com.marcusrosado.diablo.core.room.dayTitle
import com.marcusrosado.diablo.core.room.readReminders
import com.marcusrosado.diablo.core.room.remindersByDay
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.launch

private val CLOCK = DateTimeFormatter.ofPattern("HH:mm")
private const val DAY_S = 86_400.0
private const val PANEL = "reminders"

@Composable
private fun rememberDue() = rememberAsks().filter { it.from?.conv?.startsWith(PANEL) == true }

@Composable
fun rememberReminders(now: Double): List<Coming>? {
    val raw = room(PANEL, "/v1/reminders", PANEL, rememberDue().map { it.key }).data
    return remember(raw, now) { readReminders(raw)?.filter { r -> r.left(now).let { it == null || it > 0 } } }
}

fun took(s: Double): String = when {
    s < 60 -> S.Glance.now
    s < 3_600 -> S.Glance.inTime("${(s / 60).toInt()} min")
    s < DAY_S -> S.Glance.inTime("${(s / 3_600).toInt()} h")
    else -> S.Glance.inTime("${(s / DAY_S).toInt()} d")
}

fun reminderEntry(r: Coming, now: Double, brief: Boolean = false, onClick: (() -> Unit)? = null): Entry {
    val left = r.left(now)
    return Entry(
        r.text, if (brief) "" else r.every.replaceFirstChar(Char::uppercase), key = r.id, lines = if (brief) 1 else Int.MAX_VALUE,
        lead = {
            if (left == null) Icon(Glyph.HOME, tint = Tint.sub)
            else (left / DAY_S).coerceIn(0.0, 1.0).toFloat().let { Ring(1f - it, if (it < 0.08f) Tint.attention else Tint.accent, size = 24.dp, thick = 4.dp) }
        },
        trail = left?.let { { Say(if (brief) took(it) else r.local()!!.format(CLOCK), Type.sub.quiet.tabular) } }, run = onClick,
    )
}

@Composable
fun Reminders(onBack: () -> Unit) {
    val now = rememberNow(30_000)
    val all = rememberReminders(now)
    val asks = rememberDue()
    val today = LocalDate.now()
    val sheet = LocalSheet.current
    val alerts = rememberAlerts()
    val row = { r: Coming -> reminderEntry(r, now) { sheet.open { close -> ReminderSheet(r, now, today, close) } } }
    val days = remember(all) { remindersByDay(all.orEmpty()) }
    val held = all.orEmpty().filter { it.at == null }
    val soon = days.takeWhile { it.first <= today.plusDays(1) }
    RoomPage(
        S.reminders, onBack, foot = TalkFoot(Place.REMINDERS),
        first = { wide ->
            if (!alerts.on) Banner(S.Alerts.off, S.Alerts.turnOn, onClick = alerts.turnOn)
            if (all == null) Waits() else {
                for (ask in asks) AskCard(ask, kind = false)
                if (all.isEmpty() && asks.isEmpty()) Alone(Doing.RESTING, S.Remind.empty)
                for ((day, rows) in if (wide) soon else days) Entries(rows.map(row), title = titleOf(day, today))
                if (!wide || soon.isEmpty()) Entries(held.map(row), title = S.Remind.held)
            }
        },
        second = { wide ->
            if (wide) {
                for ((day, rows) in days.drop(soon.size)) Entries(rows.map(row), title = titleOf(day, today))
                if (soon.isNotEmpty()) Entries(held.map(row), title = S.Remind.held)
            }
        },
    )
}

fun titleOf(day: LocalDate, today: LocalDate) = if (day == today.plusDays(1)) S.tomorrow else dayTitle(day, today)

@Composable
private fun ColumnScope.ReminderSheet(r: Coming, now: Double, today: LocalDate, close: () -> Unit) {
    val diablo = LocalDiablo.current
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var fault by remember { mutableStateOf<String?>(null) }
    val at = r.local()
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Say(r.text, Type.title)
        Say(listOfNotNull(at?.let { "${titleOf(it.toLocalDate(), today)} ${it.format(CLOCK)}" } ?: S.Remind.held, r.left(now)?.let(::took)).joinToString(", "), Type.row.quiet)
        if (r.every.isNotEmpty()) Say(r.every.replaceFirstChar(Char::uppercase), Type.row.quiet)
    }
    Fault(fault)
    BigButton(S.Remind.cancel, Modifier.fillMaxWidth(), enabled = !busy, glyph = Glyph.TRASH, fill = Tint.scheme.error, ink = Tint.scheme.onError) {
        busy = true
        scope.launch {
            val out = diablo.engine.act(jsonOf("module" to PANEL, "action" to "cancel", "args" to jsonOf("id" to (r.id.toLongOrNull() ?: r.id))), PANEL)
            busy = false
            if (out is Said.No) fault = out.why.ifEmpty { S.offline } else {
                diablo.rooms.again(PANEL)
                close()
            }
        }
    }
}

@Composable
fun ReminderTile(onClick: () -> Unit) {
    val now = rememberNow(30_000)
    val all = rememberReminders(now) ?: return
    val next = all.filter { it.at != null }.take(4)
    Tile(Glyph.BELL, S.reminders, onClick) { if (next.isEmpty()) Say(S.Glance.nothing, Type.sub.quiet) else Entries(next.map { reminderEntry(it, now, brief = true) }, flat = true) }
}
