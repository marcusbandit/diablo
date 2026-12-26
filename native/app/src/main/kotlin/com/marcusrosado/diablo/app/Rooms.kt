package com.marcusrosado.diablo.app

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.EngineState
import com.marcusrosado.diablo.core.engine.Link
import com.marcusrosado.diablo.core.engine.Said
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.serialization.json.JsonObject

val LocalDiablo = staticCompositionLocalOf<Diablo> { error("no Diablo here") }

@Composable
fun <T> pick(how: (EngineState) -> T): T {
    val engine = LocalDiablo.current.engine
    val flow = remember(engine) { engine.state.map(how).distinctUntilChanged() }
    val value by flow.collectAsState(remember(engine) { how(engine.state.value) })
    return value
}

data class Room(val data: JsonObject?, val failed: Boolean = false, val wipes: Int = 0)

class Rooms(private val engine: Engine) {
    private val held = mutableStateMapOf<String, Room>()

    private val wipes: Int get() = engine.state.value.wipes

    operator fun get(key: String): Room = held[key]?.takeIf { it.wipes == wipes } ?: Room(engine.kept(key), wipes = wipes)

    suspend fun read(key: String, path: String): JsonObject? {
        val at = wipes
        val said = engine.tell { it.get(path, 15_000) }
        if (at != wipes) return null
        val was = get(key).data
        if (said is Said.Ok) {
            engine.keep(key, said.value)
            held[key] = Room(said.value, wipes = at)
            return said.value
        }
        held[key] = Room(was, failed = true, wipes = at)
        return null
    }

    fun put(key: String, value: JsonObject) {
        engine.keep(key, value)
        held[key] = Room(value, wipes = wipes)
    }

    private val asked = mutableStateMapOf<String, Int>()

    fun asked(panel: String?): Int = panel?.let { asked[it] } ?: 0

    fun again(panel: String) {
        asked[panel] = asked(panel) + 1
    }
}

private const val EVERY_MS = 5 * 60_000L

@Composable
fun room(key: String, path: String?, panel: String? = null, again: Any? = null): Room {
    val rooms = LocalDiablo.current.rooms
    val online = pick { it.link == Link.ONLINE }
    val tick = pick { s -> panel?.let { s.panels[it] } ?: 0 }
    val mine = rooms.asked(panel)
    val wipes = pick { it.wipes }
    LaunchedEffect(key, path, online, tick, mine, again, wipes) {
        if (!online || path == null) return@LaunchedEffect
        while (true) {
            rooms.read(key, path)
            delay(EVERY_MS)
        }
    }
    return rooms[key]
}
