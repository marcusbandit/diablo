package com.marcusrosado.diablo.core.engine

import com.marcusrosado.diablo.core.hub.LiveTurn
import com.marcusrosado.diablo.core.hub.TurnNote
import com.marcusrosado.diablo.core.hub.TurnStep
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.whole
import com.marcusrosado.diablo.core.words
import kotlinx.serialization.json.JsonObject

data class LiveReply(
    val id: String,
    val section: String,
    val clientId: String?,
    val persona: String?,
    val state: String,
    val steps: List<TurnStep>,
    val notes: List<TurnNote>,
    val since: Double,
    val n: Int,
    val text: String,
    val message: Long? = null,
    val reply: Long? = null,
) {
    val done: Boolean get() = state == "done"
}

class LiveReplies {
    private val turns = LinkedHashMap<String, LiveReply>()
    private val gone = ArrayDeque<String>()
    private val seen = HashMap<String, Double>()
    private val torn = LinkedHashMap<String, MutableList<JsonObject>>()

    fun list(): List<LiveReply> = turns.values.toList()
    fun one(id: String): LiveReply? = turns[id]

    private fun forget(id: String) {
        if (id.isEmpty() || id in gone) return
        gone.addLast(id)
        while (gone.size > GONE_KEPT) gone.removeFirst()
    }

    fun apply(event: JsonObject, now: Double): Boolean {
        val kind = event.text("kind")
        if (kind != "turn" && kind != "turn_text") return true
        val section = event.text("section")
        val id = event["turn"].words
        if (section.isEmpty() || id.isEmpty() || id in gone) return true
        val was = turns[id]?.takeUnless { it.done }
        val n = event.whole("n")?.toInt() ?: 0
        if (was != null && n != 0 && n <= was.n) return true
        val whole = n == 0 || n == (was?.n ?: 0) + 1
        val known = if (kind == "turn") state(event, section, id, n, was, now) else write(event, n, was)
        val state = event.text("state")
        if (state == "done" || state == "failed") return true
        val late = torn[id]
        if (late != null) late.add(event) else if (!known || !whole) torn[id] = mutableListOf(event)
        return id !in torn
    }

    private fun state(event: JsonObject, section: String, id: String, n: Int, was: LiveReply?, now: Double): Boolean {
        val state = event.text("state")
        if (state == "done" || state == "failed") {
            forget(id)
            torn.remove(id)
            if (was == null) return true
            if (was.text.isNotEmpty() && state == "done") turns[id] = was.copy(state = "done", n = n, reply = event.whole("id")) else drop(id)
            return true
        }
        if (state != "thinking" && state != "doing") return true
        val turn = was ?: LiveReply(id, section, event["client_id"].words.ifEmpty { null }, event["persona"].text?.ifEmpty { null }, "thinking", emptyList(), emptyList(), now, 0, "")
        if (was == null) seen[id] = now
        val steps = if (state == "doing") turn.steps + TurnStep(event.text("step"), event.text("tool")) else turn.steps
        turns[id] = turn.copy(state = state, steps = steps, n = n)
        return true
    }

    private fun write(event: JsonObject, n: Int, was: LiveReply?): Boolean {
        if (was == null) return false
        val at = event.whole("at")?.toInt() ?: 0
        if (at > was.text.length) return false
        val note = event.text("note")
        val notes = if (note.isEmpty()) was.notes else was.notes + TurnNote(event.whole("after")?.toInt() ?: was.steps.size, note)
        turns[was.id] = was.copy(text = was.text.take(at) + event.text("add"), n = n, notes = notes)
        return true
    }

    fun load(live: List<LiveTurn>, asked: Double): Boolean {
        val named = live.map { it.turn }.toSet()
        for (turn in list()) {
            if (turn.done || turn.id in named || (seen[turn.id] ?: 0.0) >= asked) continue
            forget(turn.id)
            if (turn.text.isNotEmpty()) turns[turn.id] = turn.copy(state = "done") else drop(turn.id)
        }
        torn.keys.filter { it in gone || (it !in named && it !in turns) }.forEach(torn::remove)
        for (t in live) {
            val was = turns[t.turn]
            val late = torn[t.turn]
            if (t.turn in gone || (late == null && was != null && was.n > t.n)) continue
            torn.remove(t.turn)
            turns[t.turn] = LiveReply(t.turn, t.section, t.clientId, t.persona, t.state, t.steps, t.notes, t.since, t.n, t.text, t.message)
            if (was == null) seen[t.turn] = asked
            late?.forEach { apply(it, asked) }
        }
        return torn.isEmpty()
    }

    fun settle(id: String) {
        forget(id)
        drop(id)
    }

    private fun drop(id: String) {
        turns.remove(id)
        seen.remove(id)
        torn.remove(id)
    }

    fun clear() {
        turns.clear()
        seen.clear()
        torn.clear()
    }

    private companion object {
        const val GONE_KEPT = 200
    }
}

sealed interface Work {
    data class Note(val text: String) : Work
    data class Step(val step: TurnStep) : Work
}

fun workOf(steps: List<TurnStep>, notes: List<TurnNote>): List<Work> = buildList {
    for (i in 0..steps.size) {
        notes.filter { it.after == i || (i == steps.size && it.after > i) }.forEach { add(Work.Note(it.text)) }
        steps.getOrNull(i)?.let { add(Work.Step(it)) }
    }
}
