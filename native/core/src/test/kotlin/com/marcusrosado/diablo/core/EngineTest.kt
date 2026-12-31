package com.marcusrosado.diablo.core

import com.marcusrosado.diablo.core.chat.asked
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.EngineOptions
import com.marcusrosado.diablo.core.engine.EngineState
import com.marcusrosado.diablo.core.engine.Link
import com.marcusrosado.diablo.core.engine.MemoryDisk
import com.marcusrosado.diablo.core.engine.MemorySecrets
import com.marcusrosado.diablo.core.engine.PairingFault
import com.marcusrosado.diablo.core.engine.ShownState
import com.marcusrosado.diablo.core.hub.Attached
import java.io.File
import java.nio.file.Files
import java.util.concurrent.CountDownLatch
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeoutOrNull
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class EngineTest {
    private val hub = FakeHub()
    private val disk = MemoryDisk()
    private val secrets = MemorySecrets()
    private val dir = Files.createTempDirectory("engine").toFile()
    private val engines = ArrayList<Engine>()

    private fun engine() = Engine(EngineOptions(disk, secrets, "Test phone", dir, retryMs = 200, streamRetryMs = 50, shareMs = 20, leaveMs = 20, handoverMs = 400)).also {
        engines += it
        it.start()
        it.setForeground(true)
    }

    @After
    fun close() {
        engines.forEach { it.stop() }
        hub.close()
        dir.deleteRecursively()
    }

    private suspend fun Engine.until(why: String, ok: (EngineState) -> Boolean): EngineState =
        withTimeoutOrNull(8_000) { state.first(ok) } ?: throw AssertionError("$why, still ${state.value}")

    private fun EngineState.talk(section: String = "diablo") = lines[section].orEmpty()

    private suspend fun paired(): Engine = engine().also {
        it.pairFrom("diablo-native://pair?host=${hub.base}&code=ABCD-EFGH")
        it.until("online") { s -> s.link == Link.ONLINE }
    }

    private suspend fun eventually(why: String, ok: () -> Boolean) {
        withTimeoutOrNull(5_000) { while (!ok()) delay(10) } ?: throw AssertionError(why)
    }

    @Test
    fun pairsAndTalks() = runBlocking {
        hub.say("assistant", "Good morning, sir.")
        val e = paired()
        assertEquals("Test phone", e.state.value.device?.name)
        e.until("history") { it.talk().any { l -> l.text == "Good morning, sir." } }
        e.send("hello")
        val s = e.until("answer") { it.talk().lastOrNull()?.text == "You said hello, sir." && !it.sending }
        assertEquals(listOf("Good morning, sir.", "hello", "You said hello, sir."), s.talk().map { it.text })
        assertTrue(s.talk().all { it.state == ShownState.SENT })
        assertTrue(s.talk()[1].key.startsWith("o"))
    }

    @Test
    fun wrongCodeSaysSo() = runBlocking {
        val e = engine()
        e.pairFrom("${hub.base}/pair?code=WRONG")
        assertEquals(PairingFault.NOT_A_CODE, e.until("refusal") { it.pairing.fault != null }.pairing.fault)
        e.pairFrom("${hub.base}/pair?code=WRNG-CODE")
        assertEquals(PairingFault.UNKNOWN_CODE, e.until("refusal") { it.pairing.fault == PairingFault.UNKNOWN_CODE }.pairing.fault)
        assertEquals(Link.UNPAIRED, e.state.value.link)
    }

    @Test
    fun openedLinkToANewHubAsksFirst() = runBlocking {
        val e = engine()
        e.pairFrom("diablo-native://pair?host=${hub.base}&code=ABCD-EFGH", opened = true)
        assertEquals(hub.base, e.until("question") { it.pairing.confirm != null }.pairing.confirm?.host)
        assertTrue(hub.asked.none { it.path == "/v1/pair" })
        e.confirmHost(true)
        e.until("online") { it.link == Link.ONLINE }
        Unit
    }

    @Test
    fun keepsLinesWhileOfflineAndSendsEachOnce() = runBlocking {
        val e = paired()
        hub.down()
        e.reconnect()
        e.until("offline") { it.link == Link.OFFLINE }
        e.send("one")
        e.send("two")
        val waiting = e.until("queued") { it.talk().size == 2 }
        assertTrue(waiting.talk().all { it.state == ShownState.QUEUED })
        hub.up()
        e.until("sent") { it.talk().count { l -> l.role == "assistant" } == 2 && it.talk().all { l -> l.state == ShownState.SENT } }
        assertEquals(listOf("one", "two"), hub.messages.filter { it.text("role") == "user" }.map { it.text("text") })
    }

    @Test
    fun queuedLineSurvivesARestart() = runBlocking {
        val e = paired()
        hub.down()
        e.reconnect()
        e.until("offline") { it.link == Link.OFFLINE }
        e.send("remember me")
        e.until("queued") { it.talk().size == 1 }
        e.flushed()
        e.stop()
        val again = engine()
        assertEquals("remember me", again.until("kept") { it.talk().isNotEmpty() }.talk().single().text)
        hub.up()
        again.until("answered") { it.talk().lastOrNull()?.role == "assistant" }
        assertEquals(1, hub.messages.count { it.text("role") == "user" })
    }

    @Test
    fun aSecondLineGoesWhileTheFirstTurnRuns() = runBlocking {
        val e = paired()
        hub.hold = CountDownLatch(1)
        e.send("long one")
        e.until("taken") { it.talk().any { l -> l.id != null } }
        e.send("and this")
        eventually("the second line waited for the reply") { hub.messages.count { it.text("role") == "user" } == 2 }
        hub.hold!!.countDown()
        e.until("both answered") { it.talk().count { l -> l.role == "assistant" } == 2 && !it.sending }
        Unit
    }

    @Test
    fun refusedLineCanGoAgainOrLeave() = runBlocking {
        val e = paired()
        hub.chatStatus = 422
        hub.chatDetail = "too long"
        e.send("no")
        val failed = e.until("failure") { it.talk().lastOrNull()?.state == ShownState.FAILED }.talk().last()
        assertEquals("too long", failed.error)
        hub.chatStatus = 200
        e.retry(failed.clientId!!)
        e.until("sent") { it.talk().lastOrNull()?.role == "assistant" }
        hub.chatStatus = 422
        e.send("never mind")
        val second = e.until("second failure") { it.talk().lastOrNull()?.state == ShownState.FAILED }.talk().last()
        e.discard(second.clientId!!)
        e.until("gone") { it.talk().none { l -> l.text == "never mind" } }
        Unit
    }

    @Test
    fun liveReplyGrowsAndBecomesTheStoredOne() = runBlocking {
        val e = paired()
        eventually("no stream") { hub.listening > 0 }
        val turn = arrayOf("section" to "diablo", "turn" to "9", "client_id" to "desk-1")
        hub.emit(jsonOf(*turn, "kind" to "turn", "state" to "thinking", "n" to 1))
        hub.emit(jsonOf(*turn, "kind" to "turn_text", "at" to 0, "add" to "Three ", "n" to 2))
        hub.emit(jsonOf(*turn, "kind" to "turn_text", "at" to 6, "add" to "sets", "n" to 3))
        val live = e.until("live words") { it.talk().lastOrNull()?.text == "Three sets" }.talk().last()
        assertEquals(ShownState.LIVE, live.state)
        val id = hub.say("assistant", "Three sets done, sir.", clientId = "desk-1")
        hub.emit(jsonOf(*turn, "kind" to "turn", "state" to "done", "id" to id, "n" to 4))
        val done = e.until("stored words") { it.talk().singleOrNull()?.state == ShownState.SENT }.talk().single()
        assertEquals("Three sets done, sir.", done.text)
        assertEquals(live.key, done.key)
    }

    @Test
    fun revokedDeviceForgetsWhatItHeld() = runBlocking {
        hub.say("assistant", "Private, sir.")
        val e = paired()
        e.until("history") { it.talk().isNotEmpty() }
        hub.token = "token-2"
        e.reconnect()
        val s = e.until("refused") { it.link == Link.REFUSED }
        assertTrue(s.talk().isEmpty())
        e.flushed()
        assertNull(disk.read("messages-diablo"))
    }

    @Test
    fun marksWhatHeSawAndShowsWhatHeDidNot() = runBlocking {
        hub.say("assistant", "Old, sir.")
        val e = paired()
        e.until("history") { it.talk().isNotEmpty() }
        val news = hub.say("assistant", "New, sir.")
        assertEquals(news, e.until("unread") { it.unread["diablo"] != null }.unread["diablo"])
        e.look("talk", "diablo", seeing = true, atEnd = true)
        eventually("not shared") { hub.read["diablo"] == news }
    }

    @Test
    fun answersAQuestion() = runBlocking {
        hub.questions += jsonOf("id" to "q1", "question" to "Rice or pasta?", "options" to listOf(jsonOf("label" to "Rice"), jsonOf("label" to "Pasta")), "state" to "pending")
        val e = paired()
        val q = e.until("question") { it.questions.isNotEmpty() }.questions.single()
        assertTrue(asked(q).simple)
        assertNull(e.answer(q, listOf(1)))
        assertEquals("[1]", hub.asked.last { it.path == "/v1/questions/q1/answer" }.body["choices"].toString())
        e.until("reply") { it.questions.isEmpty() && it.talk().any { l -> l.text == "Noted, sir." } }
        Unit
    }

    @Test
    fun lostFileFailsTheLine() = runBlocking {
        val e = paired()
        e.send("", files = listOf(Attached(name = "photo.jpg", mediaType = "image/jpeg", local = "$dir/none.jpg")))
        val l = e.until("failure") { it.talk().lastOrNull()?.state == ShownState.FAILED }.talk().last()
        assertEquals("File no longer on phone", l.error)
    }

    private fun photo(name: String) = File(dir, "sent/$name").apply {
        parentFile.mkdirs()
        writeText("abc")
    }

    @Test
    fun aLineRemovedDuringItsUploadIsNotSent() = runBlocking {
        val e = paired()
        hub.slow = CountDownLatch(1)
        e.send("look", files = listOf(Attached(name = "photo.jpg", mediaType = "image/jpeg", local = photo("a.jpg").path)))
        eventually("no upload") { hub.asked.any { it.path == "/v1/files" } }
        e.discard(e.state.value.talk().last().clientId!!)
        e.until("gone") { it.talk().isEmpty() }
        hub.slow!!.countDown()
        e.send("after")
        e.until("the next line") { it.talk().any { l -> l.text == "You said after, sir." } }
        assertTrue(hub.asked.none { it.path == "/v1/chat" && it.body.text("text") == "look" })
    }

    @Test
    fun aSentFileLeavesNoCopy() = runBlocking {
        val e = paired()
        val file = photo("b.jpg")
        e.send("look", files = listOf(Attached(name = "photo.jpg", mediaType = "image/jpeg", local = file.path)))
        e.until("reply") { it.talk().any { l -> l.text == "You said look, sir." } }
        eventually("the copy stays") { !file.exists() }
        assertEquals(1, File(dir, "seen").listFiles()!!.size)
    }

    @Test
    fun oldCopiesNothingNamesAreSwept() = runBlocking {
        val lost = photo("lost.jpg").apply { setLastModified(0) }
        val drafted = photo("drafted.jpg").apply { setLastModified(0) }
        val fresh = photo("fresh.jpg")
        engine().sweep(setOf("drafted.jpg"))
        eventually("the lost copy stays") { !lost.exists() }
        assertTrue(drafted.exists())
        assertTrue(fresh.exists())
    }

    @Test
    fun deliversInTheBackground() = runBlocking {
        val e = paired()
        hub.down()
        e.reconnect()
        e.until("offline") { it.link == Link.OFFLINE }
        e.send("later")
        e.until("queued") { it.talk().size == 1 }
        e.setForeground(false)
        hub.up()
        assertTrue(e.deliver(6_000))
        assertNotNull(hub.messages.firstOrNull { it.text("text") == "later" })
    }

    @Test
    fun unpairingWipesThePhone() = runBlocking {
        hub.say("assistant", "Private, sir.")
        val e = paired()
        e.until("history") { it.talk().isNotEmpty() }
        e.keep("meals", jsonOf("a" to 1))
        e.unpair()
        assertNull(secrets.get())
        assertNull(e.kept("meals"))
        assertEquals(1, e.state.value.wipes)
        assertEquals(Link.UNPAIRED, e.state.value.link)
        assertTrue(e.state.value.talk().isEmpty())
    }

    @Test
    fun aHubThatDoesNotKnowThisPhoneGetsNothing() = runBlocking {
        val e = paired()
        hub.down()
        hub.knows = false
        hub.asked.clear()
        hub.up()
        e.reconnect()
        e.until("offline") { it.link == Link.OFFLINE }
        e.send("for the hub only")
        e.until("queued") { it.talk().size == 1 }
        delay(600)
        assertTrue(hub.asked.all { it.path == "/v1/health" })
        hub.down()
        hub.knows = true
        hub.up()
        e.reconnect()
        e.until("given") { hub.messages.any { m -> m.text("text") == "for the hub only" } }
        Unit
    }
}
