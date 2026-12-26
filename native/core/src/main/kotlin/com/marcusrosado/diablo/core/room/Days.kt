package com.marcusrosado.diablo.core.room

import com.marcusrosado.diablo.core.chat.Words
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.temporal.TemporalAdjusters
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.pow

const val MEAL_ROLL = 4
const val TRAIN_ROLL = 7

fun dayAt(roll: Int, now: LocalDateTime = LocalDateTime.now()): LocalDate = now.minusHours(roll.toLong()).toLocalDate()

fun isoDay(text: String?): LocalDate? = text?.let { runCatching { LocalDate.parse(it) }.getOrNull() }

fun mondayOf(day: LocalDate): LocalDate = day.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))

fun daysFrom(since: LocalDate, until: LocalDate): List<LocalDate> = generateSequence(since) { it.plusDays(1) }.takeWhile { it <= until }.toList()

fun letterOf(day: LocalDate): String = Words.weekdays[day.dayOfWeek.ordinal].take(1)
fun shortMonth(day: LocalDate): String = Words.months[day.monthValue - 1].take(3)
fun shortDate(day: LocalDate): String = "${day.dayOfMonth} ${shortMonth(day)}"

fun dayTitle(day: LocalDate, today: LocalDate): String = when (day) {
    today -> Words.TODAY
    today.minusDays(1) -> Words.YESTERDAY
    else -> "${Words.weekdays[day.dayOfWeek.ordinal].take(3)} ${day.dayOfMonth} ${Words.months[day.monthValue - 1]}" + if (day.year == today.year) "" else " ${day.year}"
}

data class Scale(val top: Double, val step: Double) {
    val marks: List<Double> get() = generateSequence(step) { it + step }.takeWhile { it <= top + step * 1e-6 }.toList()
}

fun scaleOf(max: Double, lines: Int = 3, whole: Boolean = false): Scale {
    if (max <= 0) return Scale(1.0, 1.0)
    val raw = max / lines
    val power = 10.0.pow(floor(log10(raw)))
    val step = listOf(1.0, 2.0, 2.5, 5.0, 10.0).map { it * power }.filter { !whole || it >= 1 - 1e-9 && abs(it - Math.rint(it)) < 1e-9 }.firstOrNull { it >= raw - 1e-9 } ?: 1.0
    return Scale(ceil(max / step - 1e-9) * step, step)
}

fun thousands(n: Int): String = n.toString().reversed().chunked(3).joinToString(",").reversed().replace("-,", "-")

fun fineNumber(n: Double): String = java.math.BigDecimal(n).setScale(3, java.math.RoundingMode.HALF_UP).stripTrailingZeros().toPlainString()

fun plainNumber(n: Double): String = if (n == floor(n)) n.toLong().toString() else (Math.round(n * 10) / 10.0).toString().removeSuffix(".0")
