package com.marcusrosado.diablo.core

import com.marcusrosado.diablo.core.hub.Hub
import java.util.concurrent.CopyOnWriteArrayList
import kotlinx.coroutines.CoroutineExceptionHandler
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test

class StreamTest {
    @Test
    fun leavingAStreamInTheMiddleOfALineBreaksNothing() = runBlocking {
        FakeHub().use { hub ->
            val broke = CopyOnWriteArrayList<Throwable>()
            val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO + CoroutineExceptionHandler { _, e -> broke += e })
            val talker = scope.launch { while (true) hub.emit(jsonOf("kind" to "tick")).also { delay(1) } }
            repeat(15) { round ->
                val readers = List(6) { scope.launch { Hub(hub.base, hub.token).events(20, {}) {} } }
                delay(20L + round)
                readers.forEach { it.cancel() }
                readers.joinAll()
            }
            talker.cancel()
            delay(100)
            assertEquals(emptyList<Throwable>(), broke.toList())
        }
    }
}
