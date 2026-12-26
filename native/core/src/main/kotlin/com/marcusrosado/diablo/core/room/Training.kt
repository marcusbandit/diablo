package com.marcusrosado.diablo.core.room

import com.marcusrosado.diablo.core.flag
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import java.time.LocalDate
import kotlinx.serialization.json.JsonObject

enum class Group { PUSH, PULL, LEGS, CORE, CARDIO, OTHER;
    companion object {
        fun of(text: String) = entries.firstOrNull { it.name.equals(text, ignoreCase = true) } ?: OTHER
    }
}

data class Move(val id: String, val name: String, val group: Group, val timed: Boolean, val sets: List<Int>, val kg: List<Double?>, val kinds: List<String>)
data class Session(val what: String, val minutes: Int)
data class TrainDay(val day: LocalDate, val moves: List<Move>, val trainings: List<Session>) {
    val sets: Int get() = moves.sumOf { it.sets.size }
}

data class TrainLog(val today: LocalDate, val first: LocalDate?, val days: List<TrainDay>) {
    fun between(since: LocalDate, until: LocalDate) = days.filter { it.day in since..until }
}

fun readTrainLog(o: JsonObject?): TrainLog? {
    val today = isoDay(o?.text("today")) ?: return null
    return TrainLog(today, isoDay(o!!.text("first")), o.objects("days").mapNotNull { d ->
        TrainDay(
            isoDay(d.text("day")) ?: return@mapNotNull null,
            d.objects("moves").mapNotNull { m ->
                val sets = m["sets"].list.mapNotNull { it.number?.toInt()?.takeIf { n -> n > 0 } }
                if (m.text("id").isEmpty() || sets.isEmpty()) null
                else Move(m.text("id"), m.text("name").ifEmpty { m.text("id") }, Group.of(m.text("group")), m.flag("timed"), sets, List(sets.size) { m["kg"].list.getOrNull(it).number }, List(sets.size) { m["kinds"].list.getOrNull(it).text.orEmpty() })
            },
            d.objects("trainings").mapNotNull { t -> t.number("minutes")?.toInt()?.takeIf { it > 0 }?.let { Session(t.text("what"), it) } },
        )
    })
}

typealias Counts = Map<Group, Int>

fun setsBy(days: List<TrainDay>): Counts = days.flatMap { it.moves }.groupBy { it.group }.mapValues { (_, m) -> m.sumOf { it.sets.size } }

data class Week(val monday: LocalDate, val counts: Counts?) {
    val total: Int get() = counts?.values?.sum() ?: 0
}

fun weeksOf(log: TrainLog, count: Int): List<Week> {
    val last = mondayOf(log.today)
    return (count - 1 downTo 0).map { back ->
        val monday = last.minusWeeks(back.toLong())
        val before = log.first == null || monday.plusDays(6) < log.first
        Week(monday, if (before) null else setsBy(log.between(monday, monday.plusDays(6))))
    }
}

data class Practised(val id: String, val name: String, val group: Group, val timed: Boolean, val days: Int)

fun practised(days: List<TrainDay>): List<Practised> =
    days.flatMap { d -> d.moves.map { d.day to it } }.groupBy { it.second.id }.map { (id, all) ->
        val latest = all.maxBy { it.first }.second
        Triple(Practised(id, latest.name, latest.group, latest.timed, all.map { it.first }.distinct().size), all.maxOf { it.first }, 0)
    }.sortedWith(compareByDescending<Triple<Practised, LocalDate, Int>> { it.first.days }.thenByDescending { it.second }).map { it.first }

data class Best(val day: LocalDate, val best: Int, val total: Int, val kg: Double?, val kind: String)

fun progressOf(days: List<TrainDay>, id: String): List<Best> = days.sortedBy { it.day }.mapNotNull { d ->
    val m = d.moves.firstOrNull { it.id == id } ?: return@mapNotNull null
    fun load(i: Int) = (m.kg[i] ?: 0.0) * if (m.kinds[i] == "assisted") -1 else 1
    val all = m.sets.indices.toList()
    val top = all.filter { m.kinds[it] != "assisted" }.ifEmpty { all }.maxWith(compareBy<Int> { m.sets[it] }.thenBy(::load).thenByDescending { it })
    Best(d.day, m.sets[top], m.sets.sum(), m.kg[top], m.kinds[top])
}

data class Exercise(val id: String, val name: String, val group: Group, val timed: Boolean, val aliases: List<String>, val point: String)

data class Done(val id: String, val exercise: String, val name: String, val timed: Boolean, val sets: List<Int>, val kg: Double?, val kind: String, val at: String, val effort: String, val open: Boolean, val day: String)

data class Next(val at: String, val exercise: String, val name: String, val group: Group, val sets: Int, val reps: Int, val timed: Boolean)

data class Plan(val day: LocalDate?, val label: String, val focus: String, val rest: Boolean, val gentle: Boolean, val sore: List<String>, val hurting: List<String>)

data class Logger(val today: List<Done>, val recent: List<Exercise>, val library: List<Exercise>, val plan: Plan?, val next: List<Next>, val history: Map<String, List<Done>>, val notice: String = "") {
    fun exercise(id: String): Exercise? = library.firstOrNull { it.id == id } ?: recent.firstOrNull { it.id == id }
}

private fun exercise(o: JsonObject): Exercise? = if (o.text("id").isEmpty() || o.text("name").isEmpty()) null else Exercise(o.text("id"), o.text("name"), Group.of(o.text("group")), o.flag("timed"), o.texts("aliases"), o.text("point"))

private fun done(o: JsonObject): Done? = if (o.text("id").isEmpty()) null else Done(
    o.text("id"), o.text("exercise"), o.text("name").ifEmpty { o.text("exercise") }, o.flag("timed"), o["sets"].list.mapNotNull { it.number?.toInt() },
    o["weights"].list.firstNotNullOfOrNull { it.number } ?: o.number("weight_kg"), o.text("weight_kind"), o.text("at"), o.text("effort"), o.flag("open"), o.text("day"),
)

fun readLogger(o: JsonObject?): Logger? {
    val b = o?.objects("objects")?.firstOrNull { it.text("kind") == "sets" } ?: return null
    val p = b.obj("plan")
    return Logger(
        b.objects("today").mapNotNull(::done), (b.objects("recent") + b.objects("defaults")).mapNotNull(::exercise).distinctBy { it.id }, b.objects("library").mapNotNull(::exercise),
        p?.takeIf { it.text("focus").isNotEmpty() }?.let { Plan(isoDay(it.text("day")), it.text("label").ifEmpty { it.text("focus") }, it.text("focus"), it.flag("rest"), it.flag("gentle"), it.texts("sore_parts"), (it.objects("hurting_muscles") + it.objects("hurting_tendons")).map { h -> h.text("label").ifEmpty { h.text("name") } }) },
        b.objects("next").filter { it.text("exercise").isNotEmpty() }.map { Next(it.text("at"), it.text("exercise"), it.text("name"), Group.of(it.text("group")), it.whole("sets")?.toInt() ?: 3, it.whole("reps")?.toInt() ?: 10, it.flag("timed")) },
        b.obj("history").orEmpty().mapValues { (_, v) -> v.objects.mapNotNull(::done) }, o.objects("objects").firstOrNull { it.text("kind") == "notice" }?.text("title").orEmpty(),
    )
}

data class Suggested(val sets: Int, val reps: Int, val kg: Double?, val kind: String)

fun suggest(history: List<Done>?, timed: Boolean): Suggested {
    val last = history?.firstOrNull { !it.open } ?: history?.firstOrNull()
    if (last == null || last.sets.isEmpty()) return Suggested(3, if (timed) 30 else 10, null, "")
    val top = last.sets.max()
    val reps = when (last.effort) {
        "easy" -> top + if (timed) 5 else 1
        "hard" -> last.sets.last()
        else -> top
    }
    return Suggested(last.sets.size.coerceIn(1, 10), reps.coerceAtLeast(1), last.kg, last.kind)
}

private fun squash(s: String) = s.lowercase().filter { it in 'a'..'z' || it in '0'..'9' }
private fun parts(s: String) = s.lowercase().split(Regex("[^a-z0-9]+")).filter { it.isNotEmpty() }

fun searchExercises(library: List<Exercise>, query: String, limit: Int = 12): List<Exercise> {
    val key = squash(query)
    if (key.isEmpty()) return emptyList()
    val typed = parts(query)
    return library.mapNotNull { e ->
        val names = listOf(e.name) + e.aliases
        val keys = names.map(::squash)
        val rank = when {
            keys.any { it == key || it == "${key}s" || "${it}s" == key } -> 0
            keys[0].startsWith(key) -> 1
            keys.any { it.startsWith(key) } -> 2
            typed.all { w -> names.any { n -> parts(n).any { it.startsWith(w) } } } -> 3
            keys.any { key in it } -> 4
            else -> return@mapNotNull null
        }
        rank to e
    }.sortedWith(compareBy({ it.first }, { it.second.name.length }, { it.second.name })).take(limit).map { it.second }
}

fun setsAct(exercise: Exercise, reps: List<Int>, kg: Double?, kind: String, effort: String?): JsonObject {
    val weight = kg?.takeIf { it > 0 }
    val more = arrayOf<Pair<String, Any?>>("effort" to effort, "group" to exercise.group.name.lowercase(), "timed" to exercise.timed, "weight_kg" to weight, "weight_kind" to kind.ifEmpty { "total" }.takeIf { weight != null })
    val args = if (reps.size == 1) jsonOf("exercise" to exercise.id, "did" to reps[0], *more) else jsonOf("exercise" to exercise.id, "reps" to reps, *more)
    return jsonOf("module" to "workout", "action" to if (reps.size == 1) "set" else "sets", "args" to args)
}
