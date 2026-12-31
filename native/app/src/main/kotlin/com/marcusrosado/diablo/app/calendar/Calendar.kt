package com.marcusrosado.diablo.app.calendar

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.TalkFoot
import com.marcusrosado.diablo.app.home.Place
import com.marcusrosado.diablo.app.home.Shows
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.reminders.titleOf
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.Words
import com.marcusrosado.diablo.core.engine.Link
import com.marcusrosado.diablo.core.room.*
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.YearMonth

private const val PANEL = "calendar"
private const val TILED = 4
private const val LABELS = 8

private fun inkOf(kind: String): Color = when (kind) {
    "exam" -> Tint.trouble
    "deadline" -> Tint.yellow
    else -> Tint.accent
}

private val Stand.ink: Color
    get() = when (this) {
        Stand.PASSED -> Tint.green
        Stand.ENROLLED -> Tint.listening
        Stand.PLANNED -> Tint.resting
        Stand.FAILED -> Tint.red
        Stand.UNPLACED -> Tint.attention
    }

private fun kindName(kind: String) = S.Dates.kinds[kind] ?: kind.replaceFirstChar(Char::uppercase)

private fun monthName(month: YearMonth) = "${Words.months[month.monthValue - 1]} ${month.year}"

private class Read(val dates: Dates?, val failed: Boolean)

@Composable
private fun rememberDates(): Read {
    val agenda = room("agenda", "/v1/calendars/agenda?days=$AHEAD", PANEL)
    val panel = room("panel:$PANEL", "/v1/sections/$PANEL/panel", PANEL)
    val today = LocalDate.now()
    val dates = remember(agenda.data, panel.data, today) { readDates(agenda.data, panel.data, today) }
    return Read(dates, agenda.failed && panel.failed)
}

@Composable
fun Calendar(onBack: () -> Unit) {
    val read = rememberDates()
    val dates = read.dates
    val rooms = LocalDiablo.current.rooms
    val online = pick { it.link == Link.ONLINE }
    val sheet = LocalSheet.current
    val current = YearMonth.from(dates?.today ?: LocalDate.now())
    var turned by rememberSaveable { mutableStateOf<YearMonth?>(null) }
    var picked by rememberSaveable { mutableStateOf<LocalDate?>(null) }
    val month = turned ?: current
    val turn = { to: YearMonth ->
        turned = to.takeIf { it != current }
        picked = null
    }
    RoomPage(
        S.calendar, onBack, foot = TalkFoot(Place.CALENDAR),
        actions = {
            val away = month != current || picked != null
            val before = dates != null && month > dates.first
            val after = dates != null && month < dates.last
            IconButton(Glyph.CALENDAR, S.Dates.today, enabled = away, tint = if (away) Tint.text else Tint.hisLine) { turn(current) }
            IconButton(Glyph.CHEVRON_LEFT, S.Dates.earlier, enabled = before, tint = if (before) Tint.text else Tint.hisLine) { turn(month.minusMonths(1)) }
            IconButton(Glyph.CHEVRON, S.Dates.later, enabled = after, tint = if (after) Tint.text else Tint.hisLine) { turn(month.plusMonths(1)) }
        },
        first = {
            if (dates != null) {
                Titled(monthName(month)) {
                    Month(month, dates, picked) { day ->
                        val again = day == picked
                        turn(YearMonth.from(day))
                        picked = day.takeUnless { again }
                    }
                }
                Agenda(dates, month, picked) { e -> sheet.open { DatedSheet(e, dates.today) } }
            } else if (read.failed && online) Box(Modifier.fillMaxWidth().padding(vertical = 72.dp), contentAlignment = Alignment.Center) { BigButton(S.retry) { rooms.again(PANEL) } }
            else Waits()
        },
        second = { if (dates != null) Study(dates) },
    )
}

@Composable
private fun Month(month: YearMonth, dates: Dates, picked: LocalDate?, onPick: (LocalDate) -> Unit) {
    val weeks = remember(month, dates) { monthWeeks(month, dates.entries) }
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Row(Modifier.fillMaxWidth()) { for (day in weeks[0].days) Say(letterOf(day), Type.small.quiet.copy(textAlign = TextAlign.Center), Modifier.weight(1f)) }
        for (week in weeks) Box(Modifier.fillMaxWidth().height(46.dp + LANE * week.lanes)) {
            Canvas(Modifier.matchParentSize()) {
                val slot = size.width / 7
                val round = 3.dp.toPx()
                for (s in week.spans) {
                    val left = slot * s.from + if (s.starts) slot * 0.14f else 0f
                    val right = slot * (s.to + 1) - if (s.ends) slot * 0.14f else 0f
                    pill(inkOf(s.of.kind), left, 36.dp.toPx() + LANE.toPx() * s.lane, right - left, 6.dp.toPx(), if (s.starts) round else 0f, if (s.ends) round else 0f, level = true)
                }
                val y = 39.dp.toPx() + LANE.toPx() * week.lanes
                val step = 9.dp.toPx()
                week.marks.forEachIndexed { i, kinds ->
                    val x = slot * (i + 0.5f) - step * (kinds.size - 1) / 2
                    kinds.forEachIndexed { k, kind -> drawCircle(inkOf(kind), 3.dp.toPx(), Offset(x + step * k, y)) }
                }
            }
            Row(Modifier.matchParentSize()) {
                for (day in week.days) {
                    val said = (listOf(dayTitle(day, dates.today)) + dates.on(day).map { it.title }).joinToString(", ")
                    val on = day == picked
                    val ink = when {
                        on -> Tint.scheme.onPrimary
                        day == dates.today -> Tint.accent
                        YearMonth.from(day) != month -> Tint.dim
                        day < dates.today -> Tint.sub
                        else -> Tint.text
                    }
                    Box(
                        Modifier.weight(1f).fillMaxHeight().clip(Shape.field).clickable { onPick(day) }.semantics {
                            contentDescription = said
                            selected = on
                        },
                        contentAlignment = Alignment.TopCenter,
                    ) {
                        val ring = if (day == dates.today && !on) Modifier.border(1.5.dp, Tint.accent, CircleShape) else Modifier
                        Box(Modifier.padding(top = 1.dp).size(32.dp).background(if (on) Tint.accent else Color.Transparent, CircleShape).then(ring), contentAlignment = Alignment.Center) {
                            Say("${day.dayOfMonth}", (if (on || day == dates.today) Type.sub.strong else Type.sub).ink(ink).tabular)
                        }
                    }
                }
            }
        }
    }
}

private val LANE = 8.dp

@Composable
private fun Agenda(dates: Dates, month: YearMonth, picked: LocalDate?, onOpen: (Dated) -> Unit) {
    val days = remember(dates, month, picked) { if (picked != null) listOf(picked to dates.on(picked)) else agendaFor(dates, month) }
    if (days.isEmpty()) Say(if (dates.entries.isEmpty() && dates.plans.isEmpty()) S.Dates.empty else noneOn(month.atEndOfMonth(), dates), Type.title, Modifier.padding(horizontal = 4.dp, vertical = 12.dp))
    for ((day, rows) in days) key(day) {
        val title = titleOf(day, dates.today)
        if (rows.isEmpty()) Column(Modifier.padding(horizontal = 4.dp)) { Headed(title) { Say(noneOn(day, dates), Type.title) } }
        else Entries(rows.map { e -> datedEntry(e, day, dates.today) { onOpen(e) } }, title = title)
    }
}

private fun noneOn(day: LocalDate, dates: Dates) = when {
    day < dates.today -> S.Dates.past
    day > dates.seen -> S.Dates.far
    else -> S.Dates.free
}

private fun datedEntry(e: Dated, day: LocalDate, today: LocalDate, onClick: () -> Unit) = Entry(
    e.title,
    listOfNotNull(
        kindName(e.kind).takeIf { e.kind != "event" },
        if (e.long) S.Dates.until(e.end?.takeIf { e.at != null && day == e.until }?.toString() ?: shortDay(e.until, today)) else null,
        e.source.ifEmpty { null },
    ).joinToString(", "),
    lead = { Spot(inkOf(e.kind), 12.dp) }, trail = e.at?.takeIf { day == e.day }?.let { { Say("$it", Type.sub.quiet.tabular) } },
    under = if (e.unconfirmed) ({ Tag(S.Dates.unconfirmed, Tint.attention) }) else null, run = onClick,
)

@Composable
private fun ColumnScope.DatedSheet(e: Dated, today: LocalDate) {
    val time = e.at?.let { at -> e.end?.let { S.Dates.range("$at", "$it") } ?: "$at" }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Say(e.title, Type.title)
        Say(listOfNotNull(if (e.long) S.Dates.range(titleOf(e.day, today), titleOf(e.until, today)) else titleOf(e.day, today), time).joinToString(", "), Type.row.quiet)
    }
    if (e.note.isNotEmpty()) Say(e.note, Type.row)
    Flow {
        Tag(kindName(e.kind), inkOf(e.kind))
        if (e.source.isNotEmpty()) Tag(e.source, e.color?.let { Color(0xFF000000 or it) }?.takeIf(::clear) ?: Tint.sub)
        if (e.unconfirmed) Tag(S.Dates.unconfirmed, Tint.attention)
    }
}

private fun clear(color: Color) = 0.299f * color.red + 0.587f * color.green + 0.114f * color.blue > 0.45f

@Composable
private fun Study(dates: Dates) {
    var which by rememberSaveable { mutableStateOf<Long?>(null) }
    val plan = dates.plan(which) ?: return
    Shows(if (plan.real) null else "What-if ${plan.name}")
    if (dates.plans.size > 1) Flow { for (p in dates.plans) Pick(if (p.real) S.Dates.real else p.name, p.id == plan.id) { which = p.id } }
    key(plan.id) {
        var chosen by rememberSaveable { mutableStateOf<String?>(null) }
        val term = plan.terms.firstOrNull { it.key == chosen } ?: plan.running
        Degree(plan, term) { chosen = it.key }
        if (term != null) {
            val title = "${term.name}, ${S.Dates.ects(plainNumber(term.ects))}"
            if (term.courses.isEmpty()) Say(title, Type.sub.strong.quiet, Modifier.padding(horizontal = 4.dp)) else Entries(term.courses.map(::courseEntry), title = title)
        }
        Entries(plan.loose.map(::courseEntry), title = S.Dates.stands.getValue(Stand.PASSED))
        Entries(plan.owed.map(::courseEntry), title = "${S.Dates.owed}, ${S.Dates.ects(plainNumber(plan.credits.unplaced))}")
        Entries(plan.optional.map(::courseEntry), title = "${S.Dates.optional}, ${S.Dates.ects(plainNumber(plan.credits.optional))}")
    }
}

@Composable
private fun Degree(plan: StudyPlan, term: Term?, onPick: (Term) -> Unit) {
    val sums = plan.credits
    Titled(plan.degree.ifEmpty { S.Dates.study }) {
        Figure(plainNumber(sums.passed), S.Dates.passedOf(sums.total.takeIf { it > 0 }?.let(::plainNumber)), size = 48)
        Split(sums.placed.map { (stand, n) -> stand.ink to n.toFloat() } + listOfNotNull((Tint.press to sums.missing.toFloat()).takeIf { it.second > 0 }), tall = 26.dp)
        Legend(
            sums.placed.map { (stand, n) -> Key(S.Dates.stands.getValue(stand), stand.ink, plainNumber(n)) } +
                listOfNotNull(sums.short.takeIf { it > 0 }?.let { Key(S.Dates.short, Tint.press, plainNumber(it)) }),
        )
        if (plan.terms.isNotEmpty()) {
            val stacks = plan.terms.map { t -> Stack(t.short, Stand.entries.map { it.ink to t.of(it).toFloat() }, "${t.name}, ${S.Dates.ects(plainNumber(t.ects))}") }
            Columns(stacks, chosen = plan.terms.indexOf(term).takeIf { it >= 0 }, height = 150.dp, every = (stacks.size + LABELS - 1) / LABELS) { onPick(plan.terms[it]) }
        }
    }
}

private fun graded(c: Course) = when {
    c.grade.isEmpty() || c.grade.equals(c.stand.name, ignoreCase = true) -> ""
    c.grade.length <= 3 -> S.Dates.grade(c.grade)
    else -> c.grade.replaceFirstChar(Char::uppercase)
}

private fun courseEntry(c: Course) = Entry(
    c.name,
    listOf(
        c.code, if (c.stand == Stand.FAILED) S.Dates.stands.getValue(c.stand) else "", graded(c),
        c.period.replaceFirstChar(Char::uppercase), if (c.retake && c.stand != Stand.PASSED) S.Dates.retake else "", c.note,
    ).filter { it.isNotEmpty() }.joinToString(", "),
    key = c.key, lead = { Spot(c.stand.ink, 12.dp) }, trail = { Say(plainNumber(c.ects), Type.sub.strong.tabular) },
    under = if (c.unconfirmed || c.warning.isNotEmpty()) ({
        Fault(c.warning.replaceFirstChar(Char::uppercase))
        if (c.unconfirmed) Tag(S.Dates.unconfirmed, Tint.attention)
    }) else null,
)

@Composable
fun CalendarTile(onClick: () -> Unit) {
    val dates = rememberDates().dates ?: return
    rememberNow(60_000)
    val next = dates.next(LocalDateTime.now()).take(TILED)
    Tile(Glyph.CALENDAR, S.calendar, onClick) {
        if (next.isEmpty()) Say(S.Dates.free, Type.sub.quiet)
        else Entries(next.map { e ->
            val day = e.day.coerceAtLeast(dates.today)
            val said = if (day == dates.today && !e.long && e.at != null) "${e.at}" else if (day == dates.today.plusDays(1)) S.tomorrow else shortDay(day, dates.today)
            Entry(e.title, lines = 1, lead = { Spot(inkOf(e.kind), 11.dp) }, trail = { Say(said, Type.sub.quiet.tabular) })
        }, flat = true)
    }
}
