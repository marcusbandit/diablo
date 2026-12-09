package com.marcusrosado.diablo.assist

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.random.Random

class EndpointTest {
  private val room = 60.0
  private val rand = Random(7)

  /** Frames of a slow talker: syllables, gaps between them, and drawn out fillers. */
  private fun talk(ms: Int): List<Double> {
    val out = ArrayList<Double>()
    var at = 0
    while (at < ms) {
      val filler = rand.nextInt(10) == 0
      val sound = if (filler) 700 else 160 + rand.nextInt(160)
      repeat(sound / 20) { out.add(if (filler) 500.0 + rand.nextInt(200) else 1200.0 + rand.nextInt(1500)) }
      repeat((60 + rand.nextInt(160)) / 20) { out.add(room + rand.nextInt(30)) }
      at += sound + 200
    }
    return out
  }

  private fun silence(ms: Int) = List(ms / 20) { room + rand.nextInt(30) }

  private fun run(e: Endpoint, frames: List<Double>): Pair<Endpoint.Step, Int> {
    for ((i, rms) in frames.withIndex()) {
      val step = e.frame(rms)
      if (step != Endpoint.Step.GO) return step to (i + 1) * 20
    }
    return Endpoint.Step.GO to frames.size * 20
  }

  @Test
  fun threeMinutesOfPausesAndFillersComeThroughWhole() {
    val frames = ArrayList<Double>()
    frames += silence(600)
    repeat(12) { i ->
      frames += talk(12_000)
      frames += silence(if (i % 3 == 0) 4_000 else 2_500)
    }
    val spoken = frames.size * 20
    assertTrue(spoken > 180_000)
    frames += silence(10_000)
    val (step, at) = run(Endpoint(chimeMs = 300), frames)
    assertEquals(Endpoint.Step.DONE, step)
    assertTrue("ended at $at, speech ran to $spoken", at > spoken)
    assertTrue("ended at $at", at <= spoken + Endpoint.QUIET_MS + 100)
  }

  @Test
  fun aFourSecondPauseNeverEndsTheLine() {
    val frames = talk(5_000) + silence(4_000) + talk(5_000)
    assertEquals(Endpoint.Step.GO, run(Endpoint(), frames).first)
  }

  @Test
  fun quietVoiceHeardByTheRecognizerKeepsGoing() {
    val e = Endpoint()
    repeat(100) { e.frame(1500.0) }
    repeat((Endpoint.WORDS_ALONE_MS - 1_000) / 20) { i -> assertEquals(Endpoint.Step.GO, e.frame(room, newWords = i % 50 == 0, anyWords = true)) }
  }

  @Test
  fun voicesFromATelevisionDoNotHoldTheLineOpen() {
    val e = Endpoint()
    repeat(100) { e.frame(1500.0) }
    var at = 2_000
    while (e.frame(room, newWords = true, anyWords = true) == Endpoint.Step.GO) at += 20
    assertTrue("ended at $at", at <= 2_000 + Endpoint.WORDS_ALONE_MS + Endpoint.QUIET_MS + 40)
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
}
