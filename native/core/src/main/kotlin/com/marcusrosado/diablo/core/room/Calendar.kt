package com.marcusrosado.diablo.core.room

import com.marcusrosado.diablo.core.chat.Words
import com.marcusrosado.diablo.core.flag
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.text
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.YearMonth
import kotlinx.serialization.json.JsonObject

const val AHEAD = 62
private const val PANEL_AHEAD = 7

private val KINDS = listOf("exam", "deadline", "event")

data class Dated(
    val kind: String, val title: String, val day: LocalDate, val until: LocalDate, val at: LocalTime?, val end: LocalTime?,
    val source: String, val color: Long?, val note: String, val unconfirmed: Boolean,
) {
    val long: Boolean get() = until > day
    fun on(one: LocalDate) = one in day..until
    fun over(now: LocalDateTime): Boolean = until < now.toLocalDate() || until == now.toLocalDate() && at != null && end != null && (long || end > at) && end < now.toLocalTime()
}

enum class Stand { PASSED, ENROLLED, PLANNED, FAILED, UNPLACED }

data class Course(
    val key: String, val code: String, val name: String, val ects: Double, val stand: Stand, val period: String, val grade: String,
    val retake: Boolean, val unconfirmed: Boolean, val note: String, val warning: String,
)

data class Term(val key: String, val name: String, val now: Boolean, val ects: Double, val courses: List<Course>) {
    val short: String get() = name.split(" ").let { w -> if (w.size == 2 && w[1].length == 4) "${w[0].take(3)} ${w[1].drop(2)}" else name }
    fun of(stand: Stand): Double = courses.filter { it.stand == stand }.sumOf { it.ects }
}

data class Credits(val total: Double, val passed: Double, val enrolled: Double, val planned: Double, val unplaced: Double, val optional: Double, val short: Double) {
    val placed: List<Pair<Stand, Double>> get() = listOf(Stand.PASSED to passed, Stand.ENROLLED to enrolled, Stand.PLANNED to planned).filter { it.second > 0 }
    val missing: Double get() = (total - placed.sumOf { it.second }).coerceAtLeast(0.0)
}

data class StudyPlan(
    val id: Long, val name: String, val real: Boolean, val degree: String, val credits: Credits, val terms: List<Term>,
    val loose: List<Course>, val owed: List<Course>, val optional: List<Course>,
) {
    val empty: Boolean get() = credits.total <= 0 && terms.isEmpty() && loose.isEmpty() && owed.isEmpty() && optional.isEmpty()
    val running: Term? get() = terms.firstOrNull { it.now } ?: terms.firstOrNull { t -> t.courses.any { it.stand != Stand.PASSED } } ?: terms.lastOrNull()
}

data class Dates(val today: LocalDate, val entries: List<Dated>, val plans: List<StudyPlan>, val seen: LocalDate) {
    val first: YearMonth get() = YearMonth.from(entries.minOfOrNull { it.day }?.coerceAtMost(today) ?: today)
    val last: YearMonth get() = YearMonth.from(entries.maxOfOrNull { it.until }?.coerceAtLeast(today.plusDays(AHEAD - 1L)) ?: today.plusDays(AHEAD - 1L))
    fun plan(id: Long?): StudyPlan? = plans.firstOrNull { it.id == id } ?: plans.firstOrNull { it.real }
    fun on(day: LocalDate): List<Dated> = entries.filter { it.on(day) }
    fun next(now: LocalDateTime): List<Dated> = entries.filter { !it.over(now) }
}

private fun clockOf(text: String): LocalTime? = runCatching { LocalTime.parse(text) }.getOrNull()

private val COLOR = Regex("#[0-9a-fA-F]{6}")

private fun dated(o: JsonObject): Dated? {
    val day = isoDay(o.text("day")) ?: return null
    val title = o.text("title").ifEmpty { return null }
    return Dated(
        o.text("kind"), title, day, isoDay(o.text("until"))?.coerceAtLeast(day) ?: day, clockOf(o.text("at")), clockOf(o.text("end")), o.text("source"),
        o.text("color").takeIf(COLOR::matches)?.drop(1)?.toLong(16), o.text("note"), o.flag("unconfirmed"),
    )
}

private fun course(o: JsonObject): Course? {
    val key = o.text("key").ifEmpty { return null }
    val name = o.text("name").ifEmpty { return null }
    return Course(
        key, o.text("code"), name, o.number("ects") ?: 0.0, Stand.entries.firstOrNull { it.name.equals(o.text("state"), ignoreCase = true) } ?: Stand.UNPLACED,
        o.text("period"), o.text("grade"), o["tries"].list.isNotEmpty(), o.flag("unconfirmed"), o.text("note"), o.text("warning"),
    )
}

private fun studyPlan(o: JsonObject): StudyPlan {
    val t = o.obj("totals")
    fun sum(key: String) = t?.number(key) ?: 0.0
    fun courses(from: JsonObject, key: String) = from.objects(key).mapNotNull(::course)
    return StudyPlan(
        o.number("id")?.toLong() ?: 0, o.text("name"), o.flag("real"), o.text("degree"),
        Credits(sum("total"), sum("passed"), sum("enrolled"), sum("planned"), sum("unplaced"), sum("optional"), sum("short")),
        o.objects("terms").filter { it.text("key").isNotEmpty() && it.text("name").isNotEmpty() }.map { Term(it.text("key"), it.text("name"), it.flag("now"), it.number("ects") ?: 0.0, courses(it, "courses")) },
        courses(o, "loose"), courses(o, "owed"), courses(o, "optional"),
    )
}

fun readDates(agenda: JsonObject?, panel: JsonObject?, now: LocalDate): Dates? {
    val block = panel?.objects("objects")?.firstOrNull { it.text("kind") == "calendar" }
    val whole = agenda?.takeIf { isoDay(it.text("today")) != null }
    if (whole == null && block == null) return null
    val own = block?.objects("entries").orEmpty().mapNotNull(::dated)
    val from = isoDay(whole?.text("today"))
    val entries = if (from == null) own else whole!!.objects("entries").mapNotNull(::dated) + own.filter { it.source.isEmpty() && (it.until < from || it.day > from.plusDays(AHEAD - 1L)) }
    val today = listOfNotNull(from, isoDay(block?.text("today")), now).max()
    val plans = block?.obj("study")?.objects("plans").orEmpty().map(::studyPlan)
    return Dates(
        today, entries.sortedWith(compareBy({ it.day }, { it.at ?: LocalTime.MIN })),
        plans.takeUnless { all -> all.all { it.empty } }.orEmpty(),
        from?.plusDays(AHEAD - 1L) ?: (isoDay(block?.text("today")) ?: today).plusDays(PANEL_AHEAD - 1L),
    )
}

fun agendaOf(entries: List<Dated>, from: LocalDate, to: LocalDate): List<Pair<LocalDate, List<Dated>>> =
    entries.filter { it.until >= from && it.day <= to }.groupBy { it.day.coerceAtLeast(from) }.toSortedMap().toList()

fun agendaFor(dates: Dates, month: YearMonth): List<Pair<LocalDate, List<Dated>>> {
    if (month != YearMonth.from(dates.today)) return agendaOf(dates.entries, month.atDay(1), month.atEndOfMonth())
    val near = maxOf(month.atEndOfMonth(), dates.today.plusDays(13))
    return agendaOf(dates.entries, dates.today, near).ifEmpty { agendaOf(dates.entries, dates.today, LocalDate.MAX).take(1) }
}

data class Span(val of: Dated, val lane: Int, val from: Int, val to: Int, val starts: Boolean, val ends: Boolean)

data class MonthWeek(val days: List<LocalDate>, val spans: List<Span>, val marks: List<List<String>>) {
    val lanes: Int get() = spans.maxOfOrNull { it.lane + 1 } ?: 0
}

const val LANES = 2

fun monthWeeks(month: YearMonth, entries: List<Dated>): List<MonthWeek> = generateSequence(mondayOf(month.atDay(1))) { it.plusWeeks(1) }.takeWhile { it <= month.atEndOfMonth() }.map { monday ->
    val days = List(7) { monday.plusDays(it.toLong()) }
    val held = entries.filter { it.until >= days.first() && it.day <= days.last() }
    val taken = IntArray(LANES) { -1 }
    val spans = held.filter { it.long }.sortedWith(compareBy<Dated> { it.day }.thenByDescending { it.until }).mapNotNull { e ->
        val from = (e.day.toEpochDay() - monday.toEpochDay()).coerceAtLeast(0).toInt()
        val to = (e.until.toEpochDay() - monday.toEpochDay()).coerceAtMost(6).toInt()
        val lane = taken.indexOfFirst { it < from }.takeIf { it >= 0 } ?: return@mapNotNull null
        taken[lane] = to
        Span(e, lane, from, to, e.day >= days.first(), e.until <= days.last())
    }
    val drawn = spans.map { it.of }
    val dots = held.filter { one -> drawn.none { it === one } }
    MonthWeek(days, spans, days.map { day -> dots.filter { it.on(day) }.map { it.kind }.distinct().sortedBy { k -> KINDS.indexOf(k).let { if (it < 0) KINDS.size else it } } })
}.toList()

fun shortDay(day: LocalDate, today: LocalDate): String = if (day == today) Words.TODAY else shortDate(day) + if (day.year == today.year || day < today.plusMonths(6)) "" else " ${day.year}"
