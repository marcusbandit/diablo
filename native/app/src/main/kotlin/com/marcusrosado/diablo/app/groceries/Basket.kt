package com.marcusrosado.diablo.app.groceries

import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.marcusrosado.diablo.app.Rooms
import com.marcusrosado.diablo.app.ui.S
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.Said
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.room.*
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

const val GROCERIES_PATH = "/v1/sections/groceries/panel"
private const val DOUBLE_TAP_MS = 300L

class Basket(private val engine: Engine, private val rooms: Rooms, private val scope: CoroutineScope) {
    private class Todo(val errand: Errand, val typed: Boolean)

    var held by mutableStateOf<Groceries?>(null)
        private set
    var seats by mutableStateOf<Groceries?>(null)
        private set
    var taps by mutableIntStateOf(0)
        private set
    var adds by mutableIntStateOf(0)
        private set
    var fault by mutableStateOf<String?>(null)
        private set
    var words by mutableStateOf("")
    private val todo = ArrayDeque<Todo>()
    private var running = false
    private var drafts = 0L
    private var removed = -DOUBLE_TAP_MS

    private fun truth() = readGroceries(rooms[GROCERIES].data) ?: Groceries()

    fun trouble(why: String?) {
        fault = why
    }

    fun rest() {
        seats = null
    }

    private fun stay() {
        val now = held ?: truth()
        seats = seats?.seating(now) ?: now
        taps++
    }

    fun say() {
        val names = groceryNames(words)
        if (names.isEmpty()) return
        words = ""
        for (some in names.chunked(MOST_AT_ONCE)) run(Errand.Want(some.map { Grocery(--drafts, it) }), typed = true)
        adds++
    }

    fun again(name: String) {
        stay()
        run(Errand.Want(listOf(Grocery(--drafts, name))))
    }

    fun mark(fate: Fate, item: Grocery) {
        if (fate == Fate.REMOVE) {
            val now = SystemClock.uptimeMillis()
            if (now - removed < DOUBLE_TAP_MS) return
            removed = now
        } else stay()
        run(Errand.Mark(fate, item))
    }

    fun clear() {
        rest()
        run(Errand.Clear)
    }

    private fun run(errand: Errand, typed: Boolean = false) {
        fault = null
        held = (held ?: truth()).after(errand)
        todo += Todo(errand, typed)
        if (running) return
        running = true
        scope.launch {
            try {
                while (todo.isNotEmpty()) if (!work()) rooms.read(GROCERIES, GROCERIES_PATH)
            } finally {
                held = null
                running = false
            }
        }
    }

    private suspend fun work(): Boolean {
        var sure = true
        while (todo.isNotEmpty()) {
            val act = truth().ask(todo.first().errand)
            val wipes = engine.state.value.wipes
            val said = act?.let { engine.act(it, GROCERIES) }
            val done = todo.removeFirst()
            when (said) {
                null -> sure = false
                is Said.Ok -> {
                    val fresh = said.value.panel?.let { jsonOf("section" to GROCERIES, "objects" to it) }
                    if (readGroceries(fresh) == null) sure = false else if (wipes == engine.state.value.wipes) rooms.put(GROCERIES, fresh!!)
                }
                is Said.No -> {
                    sure = false
                    val lost = if (said.status == 0) listOf(done) + todo else listOf(done)
                    if (said.status == 0) todo.clear()
                    val names = lost.filter { it.typed }.flatMap { (it.errand as Errand.Want).items }.map { it.name }
                    words = (names + words).filter { it.isNotBlank() }.joinToString(", ")
                    held = todo.fold(truth()) { all, next -> all.after(next.errand) }
                    fault = if (said.status == 0) S.offline else said.why.ifEmpty { S.offline }
                }
            }
        }
        return sure
    }
}
