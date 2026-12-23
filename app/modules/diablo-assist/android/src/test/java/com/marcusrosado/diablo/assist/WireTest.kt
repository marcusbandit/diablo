package com.marcusrosado.diablo.assist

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

  private fun wire(vararg hubs: FakeHub) = Wire(hubs.map { it.base }, "token")

  private fun Wire.ask(path: String = "/x", retrySlow: Boolean = true, readMs: Int = 2_000) =
    post(path, "application/json", readMs, retrySlow = retrySlow) { "{}".toByteArray() }.toString(Charsets.UTF_8)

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
    assertEquals(setOf("client_id", "keep"), dropped.keySet())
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
      assertEquals(JSONObject("{\"text\":\"Off.\",\"persona\":\"milim\",\"client_id\":\"one\",\"expressive\":\"[calm] Off.\"}").toMap(), hub.asked.single().json.toMap())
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
}
