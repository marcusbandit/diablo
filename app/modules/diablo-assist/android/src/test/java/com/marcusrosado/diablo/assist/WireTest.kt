package com.marcusrosado.diablo.assist

import java.util.concurrent.CompletableFuture
import kotlin.concurrent.thread
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class WireTest {
  private val line = HubLink.Line("one", "Lights off.", "diablo", "diablo", listOf("Home"), 1L, "hub")

  private fun wire(vararg hubs: FakeHub) = Wire(hubs.map { it.base }, "token", client())

  private fun Wire.ask(path: String = "/x", retrySlow: Boolean = true, readMs: Int = 2_000) =
    post(path, "application/json", readMs, retrySlow = retrySlow) { "{}".toByteArray() }.toString(Charsets.UTF_8)

  private fun fields(o: JSONObject) = o.keys().asSequence().associateWith { o[it] }

  @Test
  fun aLineAndAllThatBelongsToItShareOneConnection() = FakeHub { FakeHub.Answered("ok") }.use { hub ->
    val wire = wire(hub)
    repeat(5) { assertEquals("ok", wire.ask()) }
    assertEquals(1, hub.connections.get())
    assertEquals("token", hub.asked.first().headers["x-diablo-token"])
    assertEquals(hub.base, wire.near)
  }

  @Test
  fun aHubThatCannotTakeItHandsItOnAndTheOneThatDidIsAskedFirstFromThenOn() =
    FakeHub { FakeHub.Answered("no", 503) }.use { first ->
      FakeHub { FakeHub.Answered("ok") }.use { second ->
        val wire = wire(first, second)
        assertEquals("ok", wire.ask())
        assertEquals("ok", wire.ask())
        assertEquals(1, first.asked.size)
      }
    }

  @Test
  fun onlyTheHubThatRunsALineMayAnswerIt() = FakeHub { FakeHub.Answered("running", 409) }.use { first ->
    FakeHub { FakeHub.Answered("ok") }.use { second ->
      assertThrows(HubLink.Wait::class.java) { wire(first, second).ask() }
      assertEquals(0, second.asked.size)
    }
  }

  @Test
  fun aSlowHubIsNotDoneTwice() = FakeHub { Thread.sleep(600); FakeHub.Answered("late") }.use { first ->
    FakeHub { FakeHub.Answered("ok") }.use { second ->
      val why = assertThrows(HubLink.Failure::class.java) { wire(first, second).ask(retrySlow = false, readMs = 200) }
      assertFalse(why is HubLink.Wait)
      assertEquals(0, second.asked.size)
      assertEquals("ok", wire(first, second).ask(readMs = 200))
    }
  }

  @Test
  fun aRefusalSaysWhetherToTryAgain() {
    assertTrue(Wire.refused(503, "") is HubLink.Wait)
    assertFalse(Wire.refused(502, "the agent failed") is HubLink.Wait)
    assertEquals(404, (Wire.refused(404, "") as HubLink.Unknown).code)
  }

  @Test
  fun anAnswerIsReadWhileItIsWritten() {
    val heard = ArrayList<String>()
    FakeHub {
      FakeHub.Answered { out ->
        out.write("{\"persona\":\"milim\"}\n{\"say\":\"Off".toByteArray())
        out.write(" now.\"}\n".toByteArray())
        val from = System.nanoTime()
        while (heard.isEmpty() && System.nanoTime() - from < 2_000_000_000L) Thread.sleep(5)
        out.write("{\"done\":{\"reply\":\"Off now. Good night?\",\"id\":7,\"spoken_first\":\"Off now.\",\"rest\":\"Good night?\"}}\n".toByteArray())
      }
    }.use { hub ->
      val reply = HubLink.follow(wire(hub), line, null) { it.optString("say").ifEmpty { null }?.let(heard::add) }
      assertEquals(listOf("Off now."), heard)
      assertEquals("Good night?", reply.rest)
      assertEquals(7L, reply.id)
      assertTrue(reply.asks)
      val sent = hub.asked.single().json
      assertEquals(listOf("one", "phone", "voice", true, false), listOf(sent["client_id"], sent["source"], sent["input"], sent["stream"], sent.has("tentative")))
    }
  }

  @Test
  fun anAnswerThatBreaksOffIsAskedForAgainAndOneThatFailedIsNot() {
    FakeHub { FakeHub.Answered("{\"say\":\"Off\"}\n") }.use { hub ->
      assertThrows(HubLink.Wait::class.java) { HubLink.follow(wire(hub), line, null) {} }
    }
    FakeHub { FakeHub.Answered("{\"error\":{\"status\":502,\"detail\":\"the agent failed\"}}\n") }.use { hub ->
      val why = assertThrows(HubLink.Failure::class.java) { HubLink.follow(wire(hub), line, null) {} }
      assertFalse(why is HubLink.Wait)
    }
  }

  @Test
  fun anAnswerWhoseConnectionIsCutIsAskedForAgainUnderTheSameId() {
    var times = 0
    FakeHub {
      if (++times == 1) FakeHub.Answered { out ->
        out.write("{\"say\":\"The kitchen is dark.\"}\n{\"say\":\"So is".toByteArray())
        throw FakeHub.Cut()
      } else FakeHub.Answered("{\"done\":{\"reply\":\"The kitchen is dark. So is the hall.\",\"id\":7}}\n")
    }.use { hub ->
      val told = Told()
      val aloud = ArrayList<String>()
      val on = { it: JSONObject -> told.take(it.optString("say")).ifEmpty { null }?.let(aloud::add); Unit }
      val wire = wire(hub)
      assertThrows(HubLink.Wait::class.java) { HubLink.follow(wire, line, null, on = on) }
      told.again()
      val reply = HubLink.follow(wire, line, null, on = on)
      aloud.add(told.rest(reply, reply.text).first)
      assertEquals(listOf("The kitchen is dark.", "So is the hall."), aloud)
      assertEquals(listOf("one", "one"), hub.asked.map { it.json["client_id"] })
    }
  }

  @Test
  fun anAnswerThatWasLetGoIsNotAskedForAgain() {
    val grip = Wire.Grip()
    FakeHub { FakeHub.Answered { out -> out.write("{\"say\":\"Off.\"}\n".toByteArray()); Thread.sleep(500) } }.use { hub ->
      val why = assertThrows(HubLink.Failure::class.java) { HubLink.follow(wire(hub), line, null, grip = grip) { grip.cancel() } }
      assertFalse(why is HubLink.Wait)
    }
  }

  private val endedAt get() = System.currentTimeMillis() - 900

  @Test
  fun aKeepWhoseAnswerWasLostIsAskedOnceMoreAndCounts() {
    var times = 0
    FakeHub { FakeHub.Answered { out -> if (++times == 1) throw FakeHub.Cut() else out.write("{\"state\":\"kept\"}".toByteArray()) } }.use { hub ->
      assertEquals(HubLink.Kept.YES, HubLink.kept(wire(hub), hub.base, line, endedAt))
      assertEquals(listOf("one", "one"), hub.asked.map { it.json["client_id"] })
    }
  }

  @Test
  fun aLineOnlyGoesUnderANewIdWhenTheFirstKeepSaidGone() {
    FakeHub { FakeHub.Answered("{\"state\":\"gone\"}") }.use { hub ->
      val wire = wire(hub)
      assertEquals(HubLink.Kept.GONE, HubLink.kept(wire, hub.base, line, endedAt))
      assertEquals(1, hub.asked.size)
    }
    var times = 0
    FakeHub { FakeHub.Answered { out -> if (++times == 1) throw FakeHub.Cut() else out.write("{\"state\":\"gone\"}".toByteArray()) } }.use { hub ->
      assertEquals(HubLink.Kept.UNSURE, HubLink.kept(wire(hub), hub.base, line, endedAt))
      assertEquals(2, hub.asked.size)
    }
    FakeHub { FakeHub.Answered { throw FakeHub.Cut() } }.use { hub ->
      assertEquals(HubLink.Kept.UNSURE, HubLink.kept(wire(hub), hub.base, line, endedAt))
      assertEquals(2, hub.asked.size)
    }
  }

  @Test
  fun aKeepIsNeverRepeatedUnseenOnAConnectionThatDied() {
    var settles = 0
    FakeHub {
      if (it.path != "/v1/chat/settle") FakeHub.Answered("{}")
      else if (++settles == 1) throw FakeHub.Cut()
      else FakeHub.Answered("{\"state\":\"gone\"}")
    }.use { hub ->
      val wire = wire(hub)
      wire.ask()
      assertEquals(HubLink.Kept.UNSURE, HubLink.kept(wire, hub.base, line, endedAt))
    }
  }

  @Test
  fun aPictureTheHubNoLongerHasGoesWithTheLine() {
    for (streamed in listOf(false, true)) FakeHub {
      val image = it.takeIf { it.path == "/v1/chat" }?.json?.getJSONArray("images")?.getJSONObject(0)
      when {
        image == null -> FakeHub.Answered("{\"ref\":\"abc\"}")
        image.has("data") -> FakeHub.Answered("{\"done\":{\"reply\":\"Seen.\"}}\n")
        streamed -> FakeHub.Answered("{\"error\":{\"status\":409,\"detail\":\"no such picture\"}}\n")
        else -> FakeHub.Answered("{\"detail\":\"no such picture\"}", 409)
      }
    }.use { hub ->
      val wire = wire(hub)
      val picture = Picture(byteArrayOf(1, 2), "image/webp")
      picture.send(hub.base) { data, type -> HubLink.picture(wire, hub.base, data, type) }
      assertEquals("Seen.", HubLink.follow(wire, line, ScreenRead(emptyList(), picture)) {}.text)
      assertEquals(3, hub.asked.size)
    }
  }

  @Test
  fun afterAHubWentAwayThePictureGoesWithTheLine() {
    var times = 0
    FakeHub {
      if (it.path == "/v1/chat/picture") FakeHub.Answered("{\"ref\":\"abc\"}")
      else if (++times == 1) FakeHub.Answered("no", 503) else FakeHub.Answered("{\"done\":{}}\n")
    }.use { hub ->
      val wire = wire(hub)
      val screen = ScreenRead(emptyList(), Picture(byteArrayOf(1, 2), "image/webp"))
      screen.picture!!.send(hub.base) { data, type -> HubLink.picture(wire, hub.base, data, type) }
      assertThrows(HubLink.Wait::class.java) { HubLink.follow(wire, line, screen) {} }
      HubLink.follow(wire, line, screen) {}
      assertEquals("AQI=", hub.asked.last().json.getJSONArray("images").getJSONObject(0).optString("data"))
    }
  }

  @Test
  fun aLineSentAheadSaysSoAndIsSettledWhereItWent() = FakeHub {
    FakeHub.Answered(if (it.path == "/v1/chat/settle") "{\"state\":\"kept\"}" else "{\"done\":{\"reply\":\"Off.\"}}\n")
  }.use { hub ->
    val wire = wire(hub)
    assertEquals("Off.", HubLink.follow(wire, line, null, ahead = hub.base) {}.text)
    assertTrue(HubLink.settle(wire, hub.base, line, keep = true, endedAgoMs = 900))
    HubLink.settle(wire, hub.base, line, keep = false)
    val (chat, kept, dropped) = hub.asked.map { it.json }
    assertEquals(true, chat["tentative"])
    assertEquals(listOf("one", true, "Lights off.", 900), listOf(kept["client_id"], kept["keep"], kept["text"], kept["speech_end_ms_ago"]))
    assertEquals(setOf("client_id", "keep"), fields(dropped).keys)
  }

  @Test
  fun aPictureGoesAheadAndTheLineNamesIt() = FakeHub { FakeHub.Answered("{\"ref\":\"abc\",\"done\":{}}") }.use { hub ->
    val wire = wire(hub)
    val picture = Picture(byteArrayOf(1, 2), "image/webp")
    assertEquals("AQI=", picture.json(hub.base).getString("data"))
    picture.send(hub.base) { data, type -> HubLink.picture(wire, hub.base, data, type) }
    picture.send(hub.base) { _, _ -> error("sent twice") }
    HubLink.follow(wire, line, ScreenRead(emptyList(), picture)) {}
    assertEquals("image/webp", hub.asked.first().headers["content-type"]!!.substringBefore(';'))
    assertEquals("abc", hub.asked.last().json.getJSONArray("images").getJSONObject(0).getString("ref"))
    assertEquals("image/webp", picture.json("http://other").getString("media_type"))
  }

  @Test
  fun hisVoiceIsHeardWhileItComesAndAnOlderHubSendsItWhole() {
    val samples = ShortArray(960) { 1000 }
    val pcm = ByteArray(1920) { if (it % 2 == 0) (1000 and 0xff).toByte() else (1000 shr 8).toByte() }
    fun frame(letter: Char, data: ByteArray) = byteArrayOf(letter.code.toByte(), (data.size shr 8).toByte(), data.size.toByte()) + data
    val head = frame('h', "{\"codec\":\"pcm\",\"rate\":48000,\"skip\":0}".toByteArray())
    val felt = frame('f', "[[0,\"happy\"],[0.5,\"calm\"]]".toByteArray())
    val whole = head + frame('s', pcm) + felt + frame('e', ByteArray(0))
    FakeHub { FakeHub.Answered(if (it.json.getString("text") == "torn") head + frame('s', pcm) else whole) }.use { hub ->
      val sound = Sound("Off.")
      HubLink.speech(wire(hub), Lines.Piece("Off.", "[calm] Off."), "milim", sound, client = "one")
      assertArrayEquals(samples, ShortArray(sound.size).also { sound.copy(0, it.size, it, 0) })
      assertEquals(listOf(0f to "happy", 0.5f to "calm"), sound.felt)
      assertEquals(listOf(true, false), listOf(sound.over, sound.broken))
      assertEquals(fields(JSONObject("{\"text\":\"Off.\",\"persona\":\"milim\",\"client_id\":\"one\",\"expressive\":\"[calm] Off.\"}")), fields(hub.asked.single().json))
      val torn = Sound("torn")
      HubLink.speech(wire(hub), Lines.Piece("torn"), null, torn)
      assertTrue(torn.broken && torn.size == 960)
    }
    val wav = "RIFF0000WAVEfmt ".toByteArray() + byteArrayOf(16, 0, 0, 0, 1, 0, 1, 0, 0x80.toByte(), 0xbb.toByte(), 0, 0, 0, 0, 0, 0, 2, 0, 16, 0) +
      "data".toByteArray() + byteArrayOf(0x80.toByte(), 7, 0, 0) + pcm
    FakeHub { if (it.path == "/v1/speech") FakeHub.Answered(wav) else FakeHub.Answered("no", 404) }.use { hub ->
      val sound = Sound("Off.")
      HubLink.speech(wire(hub), Lines.Piece("Off."), null, sound)
      assertEquals(960 to false, sound.size to sound.broken)
    }
  }

  private val spoken = "h".toByteArray() + "{\"codec\":\"pcm\",\"rate\":48000,\"skip\":0}".toByteArray().let { byteArrayOf(0, it.size.toByte()) + it } +
    byteArrayOf('s'.code.toByte(), 0, 4, 1, 1, 1, 1)
  private val ended = byteArrayOf('e'.code.toByte(), 0, 0)

  @Test
  fun aSentenceAskedForWhileTheHubRestartsIsSaidOnceItIsBack() {
    val gone = FakeHub { FakeHub.Answered("") }.also { it.close() }
    val back = CompletableFuture<FakeHub>()
    thread {
      Thread.sleep(300)
      var times = 0
      back.complete(FakeHub(gone.port) { when (++times) {
        1 -> FakeHub.Answered { throw FakeHub.Cut() }
        2 -> FakeHub.Answered("", 502)
        else -> FakeHub.Answered(spoken + ended)
      } })
    }
    val sound = Sound("Off.")
    HubLink.speech(wire(gone), Lines.Piece("Off."), null, sound, patienceMs = 5_000)
    back.get().use { assertEquals(3, it.asked.size) }
    assertEquals(2 to false, sound.size to sound.broken)
  }

  @Test
  fun aSentenceIsNotAskedForAgainOnceItBeganOrItsVoiceFailedOrHeStoppedIt() {
    FakeHub { FakeHub.Answered { out -> out.write(spoken); Thread.sleep(100); throw FakeHub.Cut() } }.use { hub ->
      val sound = Sound("Off.")
      assertThrows(Exception::class.java) { HubLink.speech(wire(hub), Lines.Piece("Off."), null, sound, patienceMs = 2_000) }
      assertEquals(listOf(2, 1), listOf(sound.size, hub.asked.size))
      assertTrue(sound.broken)
    }
    FakeHub { FakeHub.Answered("the voice failed", 502) }.use { hub ->
      assertThrows(HubLink.Failure::class.java) { HubLink.speech(wire(hub), Lines.Piece("Off."), null, Sound("Off."), patienceMs = 2_000) }
      assertEquals(1, hub.asked.size)
    }
    val gone = FakeHub { FakeHub.Answered("") }.also { it.close() }
    val grip = Wire.Grip()
    thread { Thread.sleep(200); grip.cancel() }
    val began = System.nanoTime()
    assertThrows(HubLink.Failure::class.java) { HubLink.speech(wire(gone), Lines.Piece("Off."), null, Sound("Off."), grip = grip, patienceMs = 20_000) }
    assertTrue(System.nanoTime() - began < 3_000_000_000)
  }

  @Test
  fun whereTheTimeWentIsCountedFromTheEndOfWhatHeSaid() = FakeHub { FakeHub.Answered("{}") }.use { hub ->
    HubLink.timing(wire(hub), mapOf("hub_sent" to 1_800_000_000_700L, "speech_end" to 1_800_000_000_000L, "first_audio" to 1_800_000_002_400L), null, "done")
    assertEquals(fields(JSONObject("{\"hub_sent\":700,\"speech_end\":0,\"first_audio\":2400}")), fields(hub.asked.single().json.getJSONObject("points")))
  }

  @Test
  fun aLetGoRequestAsksNobodyElse() = FakeHub { Thread.sleep(400); FakeHub.Answered("late") }.use { first ->
    FakeHub { FakeHub.Answered("ok") }.use { second ->
      val grip = Wire.Grip()
      Thread { Thread.sleep(80); grip.cancel() }.start()
      val sound = Sound("x")
      assertThrows(HubLink.Failure::class.java) { HubLink.speech(wire(first, second), Lines.Piece("x"), null, sound, grip = grip) }
      assertTrue(sound.over && sound.broken)
      assertEquals(0, second.asked.size)
      assertNull(wire(first, second).near)
    }
  }

  @Test
  fun aHubThatCannotProveItselfGetsNothingAndTheNextOneIsAsked() = FakeHub(knows = false) { FakeHub.Answered("no") }.use { other ->
    assertThrows(HubLink.Away::class.java) { wire(other).ask() }
    FakeHub { FakeHub.Answered("ok") }.use { hub -> assertEquals("ok", wire(other, hub).ask()) }
    assertEquals(0, other.asked.size)
  }

  @Test
  fun aSpokenLineSaysWhetherThePhoneWasLockedAlsoAfterItWasHeld() {
    for (locked in listOf(true, false)) {
      val held = HubLink.Line.from(JSONObject(line.copy(locked = locked).json().toString()))!!
      assertEquals(locked, held.locked)
      assertEquals(locked, HubLink.turn(held, null, "").getBoolean("locked"))
    }
    val before = HubLink.Line.from(JSONObject(line.json().toString()))!!
    assertNull(before.locked)
    assertFalse(HubLink.turn(before, null, "").has("locked"))
  }
}
