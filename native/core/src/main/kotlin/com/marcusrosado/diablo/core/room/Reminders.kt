package com.marcusrosado.diablo.core.room

import com.marcusrosado.diablo.core.hub.Reminder
import com.marcusrosado.diablo.core.objects
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import kotlinx.serialization.json.JsonObject

data class Coming(val id: String, val text: String, val at: Instant?, val every: String, val task: Boolean) {
    fun local(zone: ZoneId = ZoneId.systemDefault()): LocalDateTime? = at?.let { LocalDateTime.ofInstant(it, zone) }
    fun left(now: Double): Double? = at?.let { it.epochSecond - now }
}

fun readReminders(o: JsonObject?): List<Coming>? = o?.objects("reminders")?.map(Reminder::from)?.map { r ->
    Coming(r.id, r.text, r.due?.let { runCatching { Instant.parse(it) }.getOrNull() }, r.repeats.takeIf { it != "once" }.orEmpty(), r.kind == "task")
}?.sortedWith(compareBy({ it.at == null }, { it.at }))

fun remindersByDay(all: List<Coming>, zone: ZoneId = ZoneId.systemDefault()): List<Pair<LocalDate, List<Coming>>> =
    all.mapNotNull { r -> r.local(zone)?.toLocalDate()?.let { it to r } }.groupBy({ it.first }, { it.second }).toList()
