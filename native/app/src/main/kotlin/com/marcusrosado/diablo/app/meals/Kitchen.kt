package com.marcusrosado.diablo.app.meals

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.marcusrosado.diablo.app.Rooms
import com.marcusrosado.diablo.app.ui.S
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.Said
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.room.Food
import com.marcusrosado.diablo.core.room.MealActs
import com.marcusrosado.diablo.core.room.photoAsk
import com.marcusrosado.diablo.core.room.photosOf
import com.marcusrosado.diablo.core.room.readFood
import com.marcusrosado.diablo.core.text
import java.io.File
import java.util.UUID
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

class Plate(val what: String, val foods: List<Food>, val photos: List<String>)

data class Snap(val file: File, val id: String? = null)

private const val LOG_MS = 120_000L

class Kitchen(private val engine: Engine, private val rooms: Rooms, private val scope: CoroutineScope) {
    enum class Work { LOOKING, ESTIMATING }

    var work by mutableStateOf<Work?>(null)
        private set
    var fault by mutableStateOf<String?>(null)
        private set
    var plate by mutableStateOf<Plate?>(null)
        private set
    var words by mutableStateOf("")
    val tray = mutableStateListOf<Snap>()
    var shrinking by mutableStateOf(0)
        private set
    var chats by mutableIntStateOf(0)
        private set
    private var job: Job? = null
    private var sent: Pair<String, String>? = null

    fun taken() {
        plate = null
    }

    fun trouble(why: String?) {
        fault = why
    }

    fun stop() {
        job?.cancel()
        work = null
    }

    fun shrink(by: Int) {
        shrinking = (shrinking + by).coerceAtLeast(0)
    }

    fun gather(files: List<File>, most: Int) {
        val room = (most - tray.size).coerceAtLeast(0)
        files.drop(room).forEach { it.delete() }
        tray.addAll(files.take(room).map { Snap(it) })
        if (files.size > room) fault = S.Food.most(most) else if (files.isNotEmpty()) fault = null
    }

    fun drop(snap: Snap) {
        if (work != null) return
        tray.remove(snap)
        snap.file.delete()
    }

    private fun empty() {
        tray.forEach { it.file.delete() }
        tray.clear()
    }

    fun say() {
        val text = words.trim()
        if (text.isEmpty() || work != null) return
        val id = sent?.takeIf { it.first == text }?.second ?: "meal-${UUID.randomUUID()}"
        sent = text to id
        act(MealActs.say(text, id)) { if (it) words = "" }
    }

    fun act(act: JsonObject, then: (Boolean) -> Unit = {}) {
        if (work != null) return
        work = Work.ESTIMATING
        fault = null
        job = scope.launch {
            val out = engine.act(act, "meals", LOG_MS)
            work = null
            fault = (out as? Said.No)?.let { it.why.ifEmpty { S.offline } }
            if (out is Said.Ok) {
                out.value.chat?.let {
                    engine.send(it.text, where = it.where, agent = it.agent)
                    chats++
                }
                rooms.again("meals")
            }
            then(out is Said.Ok)
        }
    }

    fun look(most: Int) {
        if (work != null || tray.isEmpty() || shrinking > 0) return
        work = Work.LOOKING
        fault = null
        job = scope.launch {
            for (i in tray.indices) {
                val snap = tray.getOrNull(i) ?: break
                if (snap.id != null) continue
                when (val up = engine.tell { it.upload("photo.jpg", "image/jpeg", snap.file) }) {
                    is Said.Ok -> tray[i] = snap.copy(id = up.value.id)
                    is Said.No -> {
                        work = null
                        fault = if (up.status == 0) S.offline else S.Food.sendFailed
                        return@launch
                    }
                }
            }
            val ids = tray.mapNotNull { it.id }
            val said = engine.tell { it.send("POST", "/v1/meals/photo", photoAsk(ids, words), LOG_MS) }
            work = null
            val draft = (said as? Said.Ok)?.value?.obj("draft")
            val foods = draft?.objects("items").orEmpty().mapNotNull(::readFood)
            fault = when {
                said is Said.No -> when (said.status) {
                    0 -> S.offline
                    403 -> S.Food.photosOff
                    413 -> if ("big" in said.why) S.Food.tooBig else S.Food.most(most)
                    422 -> if ("no food" in said.why) S.Food.noFood else S.Food.photoFailed
                    else -> S.Food.photoFailed
                }
                foods.isEmpty() -> S.Food.noFood
                else -> null
            }
            if (said is Said.No && said.status == 403) rooms.again("meals")
            if (said is Said.No && said.status == 422 && "no food" !in said.why) tray.indices.forEach { tray[it] = tray[it].copy(id = null) }
            if (foods.isNotEmpty()) {
                plate = Plate(draft!!.text("what"), foods, photosOf(draft).ifEmpty { ids })
                empty()
                words = ""
            }
        }
    }
}
