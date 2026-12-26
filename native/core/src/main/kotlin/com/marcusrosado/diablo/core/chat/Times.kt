package com.marcusrosado.diablo.core.chat

import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.temporal.ChronoUnit
import java.util.Locale

fun localTime(ts: Double, zone: ZoneId = ZoneId.systemDefault()): LocalDateTime = LocalDateTime.ofInstant(Instant.ofEpochMilli((ts * 1000).toLong()), zone)

fun dayOf(ts: Double, zone: ZoneId = ZoneId.systemDefault()): LocalDate = localTime(ts, zone).toLocalDate()

fun clock(ts: Double, zone: ZoneId = ZoneId.systemDefault()): String = localTime(ts, zone).let { String.format(Locale.ROOT, "%02d:%02d", it.hour, it.minute) }

fun dateWords(day: LocalDate, year: Boolean): String = "${day.dayOfMonth} ${Words.months[day.monthValue - 1]}" + if (year) " ${day.year}" else ""

fun dayLabel(ts: Double, now: Double, zone: ZoneId = ZoneId.systemDefault()): String {
    val day = dayOf(ts, zone)
    val today = dayOf(now, zone)
    val back = ChronoUnit.DAYS.between(day, today)
    return when {
        back <= 0 -> Words.TODAY
        back == 1L -> Words.YESTERDAY
        back < 7 -> Words.weekdays[day.dayOfWeek.value - 1]
        else -> dateWords(day, day.year != today.year)
    }
}

fun headTime(ts: Double, now: Double, zone: ZoneId = ZoneId.systemDefault()): String {
    if (ts <= 0) return ""
    val back = ChronoUnit.DAYS.between(dayOf(ts, zone), dayOf(now, zone))
    return when {
        back <= 0 -> clock(ts, zone)
        back == 1L -> "${Words.YESTERDAY} at ${clock(ts, zone)}"
        else -> dayOf(ts, zone).let { String.format(Locale.ROOT, "%02d/%02d/%d ", it.dayOfMonth, it.monthValue, it.year) } + clock(ts, zone)
    }
}

fun elapsed(seconds: Double): String {
    val s = seconds.coerceAtLeast(0.0).toLong()
    return when {
        s < 1 -> ""
        s < 60 -> "$s s"
        s < 3600 -> "${s / 60} min"
        else -> "${s / 3600} h"
    }
}

fun countdown(due: Double, now: Double): String {
    val s = (due - now).coerceAtLeast(0.0).toLong()
    val hours = s / 3600
    val minutes = s % 3600 / 60
    return when {
        s < 60 -> "$s s"
        s < 3600 -> "$minutes min"
        s < 86400 -> if (minutes > 0) "$hours h $minutes min" else "$hours h"
        else -> if (hours % 24 > 0) "${hours / 24} d ${hours % 24} h" else "${hours / 24} d"
    }
}
