package com.marcusrosado.diablo.app.meals

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.marcusrosado.diablo.app.Rooms
import com.marcusrosado.diablo.app.ui.S
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.Said
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.room.Food
import com.marcusrosado.diablo.core.room.MealActs
import com.marcusrosado.diablo.core.room.readFood
import com.marcusrosado.diablo.core.text
import java.io.File
import java.util.UUID
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

class Plate(val what: String, val foods: List<Food>, val photo: String?)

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
            if (out is Said.Ok) rooms.again("meals")
            then(out is Said.Ok)
        }
    }

    fun look(photo: File) {
        if (work != null) return
        work = Work.LOOKING
        fault = null
        job = scope.launch {
            val said = engine.tell { hub ->
                val up = hub.upload("photo.jpg", "image/jpeg", photo)
                hub.send("POST", "/v1/meals/photo", jsonOf("file" to up.id), LOG_MS)
            }
            photo.delete()
            work = null
            val draft = (said as? Said.Ok)?.value?.obj("draft")
            val foods = draft?.objects("items").orEmpty().mapNotNull(::readFood)
            fault = when {
                said is Said.No -> if (said.status == 0) S.offline else S.Food.photoFailed
                foods.isEmpty() -> S.Food.noFood
                else -> null
            }
            if (foods.isNotEmpty()) plate = Plate(draft!!.text("what"), foods, draft.text("photo").ifEmpty { null })
        }
    }
}
