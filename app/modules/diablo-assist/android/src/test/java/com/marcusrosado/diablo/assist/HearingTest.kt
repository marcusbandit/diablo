package com.marcusrosado.diablo.assist

import java.io.ByteArrayOutputStream
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class HearingTest {
  private fun bytes(from: Int, count: Int) = ByteArray(count) { (from + it).toByte() }

  /** The hub's side of a line sent in pieces (hub/sttlines.py). */
  private class Held {
    val data = ByteArrayOutputStream()
    val reads = CopyOnWriteArrayList<Pair<String, Int>>()

    fun take(at: Int, piece: ByteArray, read: String): Upload.Answer = synchronized(this) {
      if (at > data.size()) return Upload.Answer(data.size(), missing = read.isNotEmpty())
      val keep = data.toByteArray().copyOf(at) + piece
      if (keep.size > data.size()) {
        data.reset()
        data.write(keep)
      }
      if (read.isNotEmpty()) reads.add(read to piece.size)
      Upload.Answer(data.size(), read = if (read.isEmpty()) null else Read("${data.size()}", "local"))
    }
  }

  @Test
  fun onlyTheEndIsLeftToSend() {
    val hub = Held()
    val upload = Upload(hub::take)
    upload.add(bytes(0, 100))
    assertFalse(upload.due(101))
    assertTrue(upload.due(100))
    upload.piece()
    upload.add(bytes(100, 50))
    assertEquals("150", upload.read(last = false)!!.text)
    upload.add(bytes(150, 7))
    assertEquals("157", upload.read(last = true)!!.text)
    assertEquals(listOf("early" to 50, "last" to 7), hub.reads)
    assertArrayEquals(bytes(0, 157), hub.data.toByteArray())
  }

  @Test
  fun aLostPieceGoesWithTheNextAndAHubThatForgotGetsItAll() {
    val hub = Held()
    var lose = true
    val upload = Upload { at, data, read -> if (lose) throw HubLink.Wait("") else hub.take(at, data, read) }
    upload.add(bytes(0, 40))
    upload.piece()
    lose = false
    upload.add(bytes(40, 10))
    upload.piece()
    assertArrayEquals(bytes(0, 50), hub.data.toByteArray())
    hub.data.reset()
    upload.add(bytes(50, 5))
    assertEquals("55", upload.read(last = true)!!.text)
    assertArrayEquals(bytes(0, 55), hub.data.toByteArray())
  }

  @Test
  fun aLineThatDoesNotGetThroughIsGivenUp() {
    val upload = Upload { _, _, _ -> throw HubLink.Wait("") }
    upload.add(bytes(0, 40))
    repeat(3) { upload.piece() }
    assertTrue(upload.broken)
    assertFalse(upload.due(1))
    assertThrows(Upload.Broken::class.java) { upload.read(last = true) }
  }

  private fun hearing(hub: FakeHub, question: Question? = null, plain: Boolean = true) =
    Hearing({ thread(isDaemon = true) { it() } }, Wire(listOf(hub.base), "t", client()), question, plain)

  private fun until(what: () -> Boolean) {
    val from = System.nanoTime()
    while (!what()) {
      assertTrue("never came", System.nanoTime() - from < 3_000_000_000L)
      Thread.sleep(5)
    }
  }

  private val warm = "{\"ok\":true,\"lines\":[\"opus\",\"pcm\"],\"short_ms\":700}"

  @Test
  fun whatHeSaysIsThereWhenHeIsDone() {
    val held = Held()
    FakeHub {
      when (it.path) {
        "/v1/stt/warm" -> FakeHub.Answered(warm)
        "/v1/health" -> FakeHub.Answered("{\"tentative\":true}")
        else -> held.take(it.headers["x-stt-at"]!!.toInt(), it.body, it.headers["x-stt-read"].orEmpty()).let { out ->
          FakeHub.Answered("{\"have\":${out.have},\"text\":\"${out.read?.text.orEmpty()}\",\"backend\":\"local\"}")
        }
      }
    }.use { hub ->
      val hearing = hearing(hub)
      hearing.frame(bytes(0, 640))
      hearing.open()
      until { hearing.takesAhead && hub.asked.any { it.path == "/v1/stt/warm" } }
      repeat(39) { hearing.frame(bytes(0, 640)) }
      until {
        hearing.push(spoke = true, quiet = 0)
        held.data.size() >= 12_800
      }
      assertEquals("25600", hearing.read(ByteArray(0)).text)
      assertTrue(held.reads.single().second < 25_600)
      assertFalse(hub.asked.any { it.path == "/v1/stt" })
    }
  }

  @Test
  fun aHubFromBeforeGetsTheWholeClipAsAlways() = FakeHub {
    if (it.path == "/v1/stt") FakeHub.Answered("{\"text\":\"lights off\",\"backend\":\"local\"}") else FakeHub.Answered("{\"ok\":true}")
  }.use { hub ->
    val hearing = hearing(hub)
    hearing.open()
    until { hub.asked.size == 2 }
    hearing.frame(bytes(0, 640))
    hearing.push(spoke = true, quiet = 150)
    assertEquals("lights off", hearing.read(bytes(0, 99)).text)
    assertFalse(hearing.takesAhead)
    assertEquals(99, hub.asked.last().body.size)
    assertFalse(hearing.early.due(spoke = true, quiet = 900, stretch = 0))
  }

  @Test
  fun aLineThatCannotBeReadFromItsPiecesGoesWhole() = FakeHub {
    when (it.path) {
      "/v1/stt/warm" -> FakeHub.Answered(warm)
      "/v1/stt" -> FakeHub.Answered("{\"text\":\"whole\",\"backend\":\"cloud\"}")
      else -> FakeHub.Answered("no", 503)
    }
  }.use { hub ->
    val hearing = hearing(hub, plain = false)
    hearing.open()
    until { hearing.early.due(spoke = true, quiet = 300, stretch = 0) }
    hearing.frame(bytes(0, 640))
    assertEquals("whole", hearing.read(bytes(0, 9)).text)
    assertFalse(hearing.takesAhead)
  }

  private class Sent(val text: String) {
    var dropped = false
  }

  private val sent = ArrayList<Sent>()
  private val ahead = Ahead(begin = { Sent(it).also(sent::add) }, drop = { it.dropped = true })

  private fun Ahead<Sent>.pause(at: Int, reading: String?, quiet: Int = 400, open: Boolean = false) = look(at, quiet, reading, open, run = 0)

  @Test
  fun aWholeLineGoesAheadAtAPauseAndCountsWhenItIsWhatHeEndedOn() {
    ahead.pause(1, null)
    ahead.pause(1, "Lights off", quiet = 349)
    ahead.pause(1, "Lights off", open = true)
    ahead.pause(1, "Turn off the")
    assertEquals(0, sent.size)
    ahead.pause(1, "Lights off")
    ahead.pause(1, "Lights off", quiet = 900)
    assertEquals(1, sent.size)
    assertEquals(sent[0], ahead.take("lights off."))
    ahead.stop()
    assertFalse(sent[0].dropped)
  }

  @Test
  fun goingOnMakesItVoidAtOnceAndTwiceIsEnough() {
    ahead.pause(1, "Lights off")
    ahead.look(2, 0, null, open = false, run = 60)
    assertFalse(sent[0].dropped)
    ahead.look(2, 0, null, open = false, run = 100)
    assertTrue(sent[0].dropped)
    ahead.pause(2, "Lights off in the kitchen")
    ahead.look(3, 0, null, open = false, run = 200)
    ahead.pause(3, "Lights off in the kitchen now")
    assertEquals(listOf(true, true), sent.map { it.dropped })
    assertNull(ahead.take("Lights off in the kitchen now"))
  }

  @Test
  fun aClickAfterThePauseDoesNotVoidItButOtherWordsDo() {
    ahead.pause(1, "Lights off")
    ahead.pause(2, "Lights off.")
    assertFalse(sent[0].dropped)
    assertNull(ahead.take("Lights on"))
    assertTrue(sent[0].dropped)
  }

  /** Hears a line with the hub's reading of it along the way, and says after how many ms it ended. words are when the live recognizer got one more. */
  private fun ended(loud: (Int) -> Boolean, words: List<Int>, readAfter: Int?, reading: String, question: Question? = null): Int {
    val end = Endpoint()
    val hearing = Hearing({ it() }, Wire(emptyList(), "t", client()), question, plain = question == null)
    if (readAfter != null) hearing.early.reached()
    val readings = ArrayDeque<Pair<Int, Int>>()
    var had = 0
    while (true) {
      val at = end.totalMs
      while (readings.isNotEmpty() && readings.first().first <= at) hearing.early.came(readings.removeFirst().second, Read(reading, "local", quietMs = 1_200))
      val count = words.count { it <= at }
      val news = if (readAfter == null) count > had else hearing.news(end, count, had)
      val step = end.frame(if (loud(at)) 3_000.0 + at % 700 else 20.0, newWords = news, anyWords = count > 0, needed = if (readAfter == null) null else hearing.ends(end, false))
      if (step != Endpoint.Step.GO) return end.totalMs
      if (readAfter != null && hearing.early.due(end.spoke, end.quiet, end.stretch, count)) readings.add(at + readAfter to end.stretch)
      had = maxOf(had, count)
    }
  }

  @Test
  fun aLateWordKeepsAnOrdinaryLineOpenAsItDidWithoutAHubThatReadsAlong() {
    val loud = { at: Int -> at in 200..1_400 }
    val words = listOf(900, 2_300)
    val alone = ended(loud, words, null, "")
    assertEquals(alone, ended(loud, words, 200, "What is on my list for tomorrow"))
    val question = Question("q", "ja")
    assertTrue(ended(loud, words, 200, "What is on my list for tomorrow", question) < alone)
  }

  @Test
  fun noOrdinaryLineEndsSoonerBecauseTheHubReadsAlong() {
    val dice = java.util.Random(7)
    repeat(400) {
      var at = 200
      val spells = List(1 + dice.nextInt(4)) { (at until at + 160 + dice.nextInt(1_500)).also { at = it.last + 100 + dice.nextInt(1_100) } }
      val words = spells.flatMap { spell -> List(1 + dice.nextInt(4)) { spell.first + dice.nextInt(spell.last - spell.first + 1) + dice.nextInt(1_400) } }.sorted()
      val loud = { ms: Int -> spells.any { ms in it } }
      val reading = listOf("Lights off.", "What is on my list for tomorrow", "Put it on the list and")[dice.nextInt(3)]
      val alone = ended(loud, words, null, "")
      val along = ended(loud, words, 60 + dice.nextInt(900), reading)
      assertTrue("$along ms and not $alone for $spells $words", along >= alone)
    }
  }

  @Test
  fun theScreenshotGoesOnceHeBeganToSpeak() {
    val picture = Picture(byteArrayOf(1), "image/webp")
    val shots = Shots()
    assertNull(shots.take(picture))
    assertEquals(picture, shots.spoke())
    assertNull(shots.spoke())
    shots.fresh()
    assertNull(shots.spoke())
    assertEquals(picture, shots.take(picture))
    shots.fresh()
    assertNull(shots.spoke())
    shots.sent()
    assertNull(shots.take(picture))
  }

  @Test
  fun hisWordsSayWhenAnOrdinaryLineIsOver() {
    fun ends(text: String, sound: Boolean = false, talked: Int = 900, short: Int? = 700): Int? {
      val early = EarlyRead()
      early.reached()
      assertTrue(early.due(spoke = true, quiet = 300, stretch = 1))
      assertNull(early.ends(1, sound, talked, short))
      early.came(1, Read(text, "local"))
      assertNotNull(early.holds(1))
      assertNull(early.ends(2, sound, talked, short))
      return early.ends(1, sound, talked, short)
    }
    assertEquals(700, ends("next song"))
    assertNull(ends("next song", sound = true))
    assertNull(ends("next song", talked = 2_000))
    assertNull(ends("next song", short = null))
    assertNull(ends("What is the weather like tomorrow?"))
    assertEquals(Endpoint.HOLD_MS, ends("Turn off the lights and"))
    assertEquals(Endpoint.HOLD_MS, ends("I was thinking."))
  }
}
