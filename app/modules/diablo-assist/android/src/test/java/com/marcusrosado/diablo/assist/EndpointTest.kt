package com.marcusrosado.diablo.assist

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin
import kotlin.random.Random

class EndpointTest {
  private val room = 60.0
  private val rand = Random(7)

  /** One syllable: its level swells and fades, the way a voice does. */
  private fun syllable(ms: Int, peak: Double): List<Double> {
    val n = ms / 20
    return List(n) { k -> maxOf(room + 40, peak * sin(PI * (k + 0.5) / n)) }
  }

  /** Frames of a fluent talker: syllables with the short gaps between words. */
  private fun talk(ms: Int): List<Double> {
    val out = ArrayList<Double>()
    while (out.size * 20 < ms) {
      out += syllable(160 + rand.nextInt(160), 1200.0 + rand.nextInt(1500))
      repeat((40 + rand.nextInt(180)) / 20) { out.add(room + rand.nextInt(30)) }
    }
    return out
  }

  /** A drawn out "ummm": long and level. */
  private fun umm(ms: Int) = List(ms / 20) { 600.0 + rand.nextInt(60) }

  private fun silence(ms: Int) = List(ms / 20) { room + rand.nextInt(30) }

  private fun lastLoud(frames: List<Double>) = (frames.indexOfLast { it > 160.0 } + 1) * 20

  private fun run(e: Endpoint, frames: List<Double>, filler: Boolean = false): Pair<Endpoint.Step, Int> {
    for ((i, rms) in frames.withIndex()) {
      val step = e.frame(rms, trailingFiller = filler)
      if (step != Endpoint.Step.GO) return step to (i + 1) * 20
    }
    return Endpoint.Step.GO to frames.size * 20
  }

  @Test
  fun aLineEndsAboutASecondAfterTheLastWord() {
    val speech = silence(600) + talk(4_000)
    val spoken = lastLoud(speech)
    val (step, at) = run(Endpoint(chimeMs = 300), speech + silence(6_000))
    assertEquals(Endpoint.Step.DONE, step)
    val delay = at - spoken
    assertTrue("ended $delay ms after speech", delay in 1_000..1_500)
  }

  @Test
  fun pausesInsideASentenceNeverEndIt() {
    for (pause in listOf(300, 500, 700, 900)) {
      val frames = talk(2_000) + silence(pause) + talk(2_000) + silence(pause) + talk(1_000)
      assertEquals("a $pause ms pause ended the line", Endpoint.Step.GO, run(Endpoint(), frames).first)
    }
  }

  @Test
  fun aMinuteOfShortPausesComesThroughWhole() {
    val frames = ArrayList<Double>()
    frames += silence(600)
    repeat(12) { i ->
      frames += talk(4_000)
      frames += silence(if (i % 3 == 0) 1_000 else 600)
    }
    frames += talk(2_000)
    val spoken = lastLoud(frames)
    assertTrue("spoke $spoken ms", spoken > 55_000)
    frames += silence(5_000)
    val (step, at) = run(Endpoint(chimeMs = 300), frames)
    assertEquals(Endpoint.Step.DONE, step)
    assertTrue("ended at $at, speech ran to $spoken", at > spoken)
    assertTrue("ended at $at", at <= spoken + Endpoint.QUIET_MS + 100)
  }

  @Test
  fun aTrailingFillerWordWaitsALittleLonger() {
    val speech = talk(3_000)
    val spoken = lastLoud(speech)
    val (step, at) = run(Endpoint(), speech + silence(5_000), filler = true)
    assertEquals(Endpoint.Step.DONE, step)
    val delay = at - spoken
    assertTrue("ended $delay ms after speech", delay in Endpoint.HOLD_MS..Endpoint.HOLD_MS + 300)
  }

  @Test
  fun aDrawnOutUmmWaitsALittleLonger() {
    val speech = talk(3_000) + umm(700)
    val spoken = lastLoud(speech)
    val (step, at) = run(Endpoint(), speech + silence(5_000))
    assertEquals(Endpoint.Step.DONE, step)
    val delay = at - spoken
    assertTrue("ended $delay ms after the umm", delay in Endpoint.HOLD_MS..Endpoint.HOLD_MS + 300)
  }

  @Test
  fun anUmmRightAfterAWordStillWaitsALittleLonger() {
    val speech = talk(2_000) + syllable(300, 2_500.0) + umm(700)
    val spoken = lastLoud(speech)
    val (step, at) = run(Endpoint(), speech + silence(5_000))
    assertEquals(Endpoint.Step.DONE, step)
    val delay = at - spoken
    assertTrue("ended $delay ms after the umm", delay in Endpoint.HOLD_MS..Endpoint.HOLD_MS + 300)
  }

  @Test
  fun aPauseLongerThanTheWaitEndsTheLine() {
    val first = talk(2_000)
    val (step, at) = run(Endpoint(), first + silence(1_600) + talk(1_000))
    assertEquals(Endpoint.Step.DONE, step)
    assertTrue("ended at $at, before the words after the pause", at < first.size * 20 + 1_600)
  }

  @Test
  fun wordsAfterTheUmmGoBackToTheShortWait() {
    val speech = talk(2_000) + umm(700) + silence(1_500) + talk(2_000)
    val spoken = lastLoud(speech)
    val (step, at) = run(Endpoint(), speech + silence(5_000))
    assertEquals(Endpoint.Step.DONE, step)
    assertTrue("ended at $at, speech ran to $spoken", at > spoken)
    assertTrue("ended ${at - spoken} ms after speech", at - spoken <= Endpoint.QUIET_MS + 300)
  }

  @Test
  fun aClickBeforeHeSpeaksDoesNotStartTheClock() {
    val frames = silence(400) + listOf(2_500.0, 1_800.0) + silence(3_000) + talk(2_000)
    val (step, _) = run(Endpoint(), frames)
    assertEquals(Endpoint.Step.GO, step)
  }

  @Test
  fun bumpsFarApartNeverAddUpToALine() {
    val bump = listOf(2_500.0, 2_500.0)
    val frames = silence(400) + bump + silence(1_000) + bump + silence(1_000) + bump + silence(1_000) + bump + silence(3_000)
    val (step, _) = run(Endpoint(), frames)
    assertEquals(Endpoint.Step.GO, step)
  }

  @Test
  fun lateWordsFromTheRecognizerHoldTheLineOnlyBriefly() {
    val e = Endpoint()
    talk(2_000).forEach { e.frame(it) }
    repeat(900 / 20) { e.frame(room) }
    var after = 900
    var first = true
    while (e.frame(room, newWords = first, anyWords = true) == Endpoint.Step.GO) {
      first = false
      after += 20
    }
    assertTrue("ended $after ms after speech", after <= 900 + Endpoint.QUIET_MS)
  }

  @Test
  fun quietVoiceHeardByTheRecognizerKeepsGoing() {
    val e = Endpoint()
    (silence(500) + talk(2_000)).forEach { e.frame(it) }
    repeat((Endpoint.WORDS_ALONE_MS - 1_000) / 20) { i -> assertEquals(Endpoint.Step.GO, e.frame(room, newWords = i % 50 == 0, anyWords = true)) }
  }

  @Test
  fun voicesFromATelevisionDoNotHoldTheLineOpen() {
    val e = Endpoint()
    val speech = silence(500) + talk(2_000)
    speech.forEach { e.frame(it) }
    var after = speech.size * 20 - lastLoud(speech)
    while (e.frame(room, newWords = true, anyWords = true) == Endpoint.Step.GO) after += 20
    assertTrue("ended $after ms after speech", after <= Endpoint.WORDS_ALONE_MS + Endpoint.QUIET_MS + 40)
  }

  @Test
  fun neverRunsPastTheCap() {
    val (step, at) = run(Endpoint(), talk(Endpoint.MAX_MS + 60_000))
    assertEquals(Endpoint.Step.DONE, step)
    assertEquals(Endpoint.MAX_MS, at)
  }

  @Test
  fun nothingSaidIsUnheard() {
    val (step, at) = run(Endpoint(), silence(20_000))
    assertEquals(Endpoint.Step.UNHEARD, step)
    assertTrue(at <= Endpoint.WAIT_MS + 20)
  }

  @Test
  fun fillersAreTheWordsALineGoesOnFrom() {
    assertTrue(Endpoint.endsOnFiller("turn on the lights and"))
    assertTrue(Endpoint.endsOnFiller("what about, um,"))
    assertTrue(Endpoint.endsOnFiller("tænd lyset og"))
    assertFalse(Endpoint.endsOnFiller("turn on the lights"))
    assertFalse(Endpoint.endsOnFiller("what does it look like"))
    assertFalse(Endpoint.endsOnFiller("I think so"))
    assertFalse(Endpoint.endsOnFiller(""))
  }
}
