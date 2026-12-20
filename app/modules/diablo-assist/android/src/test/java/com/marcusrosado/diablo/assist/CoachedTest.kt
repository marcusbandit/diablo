package com.marcusrosado.diablo.assist

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.concurrent.thread

class CoachedTest {
  private val room = 60.0
  private val loud = 1_500.0
  private var now = 1_000L
  private val early = EarlyRead { now }.apply { reached() }

  private fun sure(text: String) = Read(text, "local", settled = true, quietMs = 0)

  private fun unsure(text: String, quietMs: Int = 1_500) = Read(text, "local", settled = false, quietMs = quietMs)

  /** Plays speech and quiet through the endpoint the way Talk does; answer is what the hub makes of each clip, sent after delay. */
  private fun play(frames: List<Double>, base: Int = 3_500, delay: Int = 600, answer: (Int) -> Read?): Triple<Int, Read?, Int> {
    val end = Endpoint(quietMs = base, holdMs = 5_000, waitMs = 12_000)
    val due = ArrayList<Pair<Int, Int>>()
    var sent = 0
    for ((i, rms) in frames.withIndex()) {
      val at = (i + 1) * Endpoint.FRAME_MS
      due.filter { it.first <= at }.forEach { early.came(it.second, answer(++sent)) }
      due.removeAll { it.first <= at }
      val step = end.frame(rms, needed = early.quiet(end.stretch))
      if (step != Endpoint.Step.GO) return Triple(at, early.last(end.stretch, 0), sent)
      if (early.due(end.spoke, end.quiet, end.stretch)) due.add(at + delay to end.stretch)
    }
    return Triple(-1, null, sent)
  }

  /** Speech goes up and down: one flat level would pass for a drawn out "ummm". */
  private fun talk(ms: Int) = List(ms / 20) { loud * if (it / 4 % 2 == 0) 0.6 else 1.4 }
  private fun quiet(ms: Int) = List(ms / 20) { room }

  @Test
  fun aClearAnswerEndsTheLineAsSoonAsTheHubHasReadIt() {
    val (at, read, sent) = play(quiet(400) + talk(800) + quiet(6_000)) { sure("水") }
    assertEquals("水", read?.text)
    assertEquals(1, sent)
    assertTrue("ended ${at - 1_200} ms after he stopped", at - 1_200 in 860..960)
  }

  @Test
  fun anAnswerTheHubIsNotSureOfWaitsForMore() {
    val (at, read, _) = play(quiet(400) + talk(800) + quiet(6_000)) { unsure("the blue bus") }
    assertEquals("the blue bus", read?.text)
    assertTrue(at - 1_200 in 1_480..1_560)
  }

  @Test
  fun wordsThatStopOnAFillerWaitLonger() {
    for (text in listOf("it is um", "水を、えっと")) {
      val (at, _, _) = CoachedTest().play(quiet(400) + talk(800) + quiet(6_000)) { unsure(text) }
      assertTrue(text, at - 1_200 in 2_580..2_660)
    }
  }

  @Test
  fun aCorrectionAfterAPauseIsReadAgainFromTheStart() {
    val words = listOf(unsure("犬が"), sure("犬が、いや、猫が好きです"))
    val (_, read, sent) = play(quiet(400) + talk(600) + quiet(900) + talk(900) + quiet(6_000)) { words[it - 1] }
    assertEquals(2, sent)
    assertEquals("犬が、いや、猫が好きです", read?.text)
  }

  @Test
  fun aReadingIsStaleOnceHeGoesOn() {
    assertTrue(early.due(true, 300, 1))
    early.came(1, sure("水"))
    assertNotNull(early.holds(1))
    assertNull(early.holds(2))
    assertEquals(0, early.quiet(1))
    assertEquals(EarlyRead.WAIT_MS, early.quiet(2))
    assertNull(early.last(2, 0))
  }

  @Test
  fun aHubWithoutItsOwnEarsIsAskedOnceAndThePauseDecides() {
    for (base in listOf(1_200, 3_500)) {
      val one = CoachedTest()
      val (at, read, sent) = one.play(quiet(400) + talk(800) + quiet(6_000), base) { null }
      assertEquals(1, sent)
      assertNull(read)
      assertTrue(at - 1_200 in base - 20..base + 40)
    }
  }

  @Test
  fun wordsTheHubDidNotHearAreNoReading() {
    val (at, read, _) = play(quiet(400) + talk(800) + quiet(6_000)) { Read("", "local", quietMs = 9_000) }
    assertNull(read)
    assertTrue(at - 1_200 in 3_480..3_540)
  }

  @Test
  fun aTapWaitsForTheReadingOnItsWayButNotForLong() {
    assertTrue(early.due(true, 320, 1))
    thread {
      Thread.sleep(40)
      early.came(1, sure("駅"))
    }
    assertEquals("駅", early.last(1, 2_000)?.text)
    val slow = EarlyRead().apply { reached() }
    slow.due(true, 320, 1)
    assertNull(slow.last(1, 30))
  }

  @Test
  fun oneClipGoesAtATime() {
    assertFalse(early.due(false, 5_000, 0))
    assertFalse(early.due(true, 280, 1))
    assertTrue(early.due(true, 300, 1))
    assertFalse(early.due(true, 320, 1))
    assertFalse(early.due(true, 300, 2))
    early.came(1, unsure("水"))
    assertTrue(early.due(true, 300, 2))
  }

  @Test
  fun wordsSaidSoftlyAfterAReadingAreReadToo() {
    assertTrue(early.due(true, 300, 1, words = 2))
    early.came(1, unsure("the side with"))
    assertFalse("the recognizer may still be catching up", early.due(true, 600, 1, words = 4))
    assertFalse(early.due(true, 1_000, 1, words = 2))
    assertTrue(early.due(true, 1_000, 1, words = 4))
    assertEquals("his turn does not wait longer for it", 1_500, early.quiet(1))
    early.came(1, unsure("the side with my good hand"))
    assertEquals("the side with my good hand", early.last(1, 0)?.text)
  }

  @Test
  fun aReadingThatFailedLeavesTheWholeClipToGo() {
    assertTrue(early.due(true, 300, 1, words = 2))
    early.came(1, unsure("the side with"))
    assertTrue(early.due(true, 1_000, 1, words = 4))
    early.came(1, null)
    assertNull(early.last(1, 0))
    assertNull(early.quiet(1))
  }

  @Test
  fun aHubThatDoesNotAnswerNeverHoldsHisTurnUp() {
    val unreached = EarlyRead()
    assertFalse(unreached.due(true, 300, 1))
    assertNull(unreached.quiet(1))
    assertNull(unreached.last(1, 2_000))
    unreached.reached()
    assertTrue(unreached.due(true, 320, 1))
  }

  @Test
  fun aQuestionNeedsItsLanguageSoAnOlderHubIsUsedAsBefore() {
    val coach = JSONObject().put("status", "asking").put("id", "q1")
    assertNull(Question.from(coach))
    assertEquals(Question("q1", "ja-JP"), Question.from(JSONObject(coach.toString()).put("hear", "ja-JP")))
    assertNull(Question.from(JSONObject(coach.toString()).put("hear", "ja-JP").put("status", "paused")))
    assertNull(Question.from(null))
    assertNull(Question.of("", "ja-JP"))
    assertNull(Question.of("q1", null))
  }

  @Test
  fun theTimesCountFromTheEndOfHisSpeech() {
    val said = Timed("local", endedAt = 10_000, wordsMs = 900).json(11_050)
    assertEquals("local", said.getString("by"))
    assertEquals(900, said.getInt("words_ms"))
    assertEquals(1_050, said.getInt("sent_ms"))
  }

  @Test
  fun japaneseWordsCountWithoutSpaces() {
    assertEquals(0, Endpoint.words(" "))
    assertEquals(3, Endpoint.words("it means water"))
    assertTrue(Endpoint.words("水を") > Endpoint.words("水"))
    assertTrue(Endpoint.endsOnFiller("水を、えっと"))
    assertFalse(Endpoint.endsOnFiller("水をください"))
  }
}
