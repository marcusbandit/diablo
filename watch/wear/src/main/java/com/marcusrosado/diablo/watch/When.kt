package com.marcusrosado.diablo.watch

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

/** A reminder's local time, short: "14:30" today, "Tomorrow 08:00", "Fri 12 Dec 09:00" later. */
object When {
    private val parsers = listOf("yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd HH:mm", "yyyy-MM-dd'T'HH:mm:ss", "yyyy-MM-dd'T'HH:mm")
        .map { DateTimeFormatter.ofPattern(it) }

    fun short(raw: String, today: LocalDate = LocalDate.now()): String {
        val text = raw.trim().take(19)
        val at = parsers.firstNotNullOfOrNull { runCatching { LocalDateTime.parse(text, it) }.getOrNull() } ?: return raw
        val time = at.format(DateTimeFormatter.ofPattern("HH:mm"))
        return when (at.toLocalDate()) {
            today -> time
            today.plusDays(1) -> "Tomorrow $time"
            else -> at.format(DateTimeFormatter.ofPattern("EEE d MMM", Locale.ENGLISH)) + " " + time
        }
    }
}
