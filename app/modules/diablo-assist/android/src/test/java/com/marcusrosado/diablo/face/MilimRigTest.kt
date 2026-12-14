package com.marcusrosado.diablo.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import kotlin.random.Random

/** The phone's half of tests/presence/milimface.test.mjs, from the same two files. */
class MilimRigTest {
  private val folder = generateSequence(File("").absoluteFile) { it.parentFile }.map { File(it, "assets/faces/milim") }.first { it.isDirectory }
  private val table = MilimTable.parse(File(folder, "faces.json").readText(), File(folder, "moments.json").readText())

  private inner class Orb(seed: Int) {
    val rig = MilimRig(table, Random(seed))
    private val under = FaceRig(Random(seed + 1))
    var now = 1_000_000L
    val worn = ArrayList<Pair<String, Long>>()

    fun stay(sig: MilimRig.Signal, ms: Long, level: Float? = 0.7f): Orb {
      val end = now + ms
      while (now < end) {
        under.step(now, mood(sig.state), level)
        rig.step(now, sig, under, level)
        if (worn.lastOrNull()?.first != rig.face) worn += rig.face to now
        now += 16
      }
      return this
    }
  }

  private fun mood(state: String) = when (state) {
    "listening" -> FaceMood.LISTENING
    "thinking" -> FaceMood.THINKING
    "speaking" -> FaceMood.SPEAKING
    "trouble" -> FaceMood.TROUBLE
    else -> FaceMood.RESTING
  }

  private fun say(feeling: String, line: Int) = MilimRig.Signal("speaking", feeling, "$line/0")
  private fun state(name: String, felt: MilimRig.Felt? = null) = MilimRig.Signal(name, felt = felt)

  @Test
  fun everyFaceHeDrewGetsWornOnThePhone() {
    val seen = HashSet<String>()
    for (feeling in table.feelings.keys) {
      val orb = Orb(feeling.length)
      for (line in 1..12) orb.stay(say(feeling, line), 6_000)
      seen += orb.worn.map { it.first }
    }
    for (name in listOf("listening", "thinking", "trouble")) seen += Orb(3).stay(state(name), 120_000).worn.map { it.first }
    seen += Orb(4).stay(say("plain", 1), 2_000).stay(state("asleep"), 30_000).worn.map { it.first }
    assertEquals(35, table.faces.size)
    assertEquals(emptySet<String>(), table.faces.keys - seen)
  }

  @Test
  fun onlyTheMouthMovesWhileSheTalks() {
    val orb = Orb(1).stay(say("sulky", 1), 1_000)
    val face = orb.rig.face
    val mouths = HashSet<String>()
    repeat(100) {
      orb.stay(say("sulky", 1), 32)
      assertEquals(face, orb.rig.face)
      mouths += orb.rig.mouth
    }
    assertTrue("mouths seen: $mouths", mouths.size >= 3)
  }

  @Test
  fun herOwnMouthShowsInEveryPauseAndAtOnceWhenItIsClosed() {
    var open = 0
    var shut = 0
    for (seed in 1..20) {
      val orb = Orb(seed).stay(say("hopeful", 1), 1_000)
      if (seed % 2 == 0) orb.stay(say("sad", 2), 4_000)
      val quick = orb.stay(say(if (seed % 2 == 0) "sad" else "hopeful", 2), 60, level = 0f).rig.mouth
      if (orb.rig.drawn!!.shut) shut += 1 else open += 1
      assertEquals(orb.rig.face, if (orb.rig.drawn!!.shut) "" else "rest", quick)
      assertEquals("", orb.stay(say("sad", 2), table.timing.quiet, level = 0f).rig.mouth)
    }
    assertTrue("open $open, shut $shut", open > 0 && shut > 0)
  }

  @Test
  fun noMouthIsDrawnTwiceInARow() {
    val rig = FaceRig(Random(9))
    var now = 1_000_000L
    var was = "" to 0
    repeat(2_000) {
      rig.step(now, FaceMood.SPEAKING, 0.7f)
      val shown = rig.mouth to rig.take
      if (shown != was) assertTrue("$was then $shown", shown.second != was.second)
      was = shown
      now += 16
    }
  }

  @Test
  fun theLastFeelingStaysThenSheWindsDownToSleep() {
    val orb = Orb(2).stay(say("annoyed", 1), 9_000)
    val face = orb.rig.face
    orb.stay(state("asleep"), table.timing.after - 100)
    assertEquals(face, orb.rig.face)
    assertTrue(orb.rig.lingering)
    assertEquals("", orb.rig.mouth)
    orb.worn.clear()
    orb.stay(state("asleep"), 25_000)
    assertEquals(listOf(face, "sleepy-1", "sleepy-2", "sleepy-3", "sleepy-4"), orb.worn.map { it.first })
  }

  @Test
  fun aShortLastSentenceStillGetsItsFace() {
    val orb = Orb(10).stay(say("joke", 1), 1_000).stay(say("sad", 2), 1_000)
    assertTrue(orb.rig.face in table.feelings.getValue("joke"))
    val face = orb.stay(state("asleep"), 200).rig.face
    assertTrue(face, face in table.feelings.getValue("sad"))
    assertEquals(face, orb.stay(state("asleep"), table.timing.after - 400).rig.face)
  }

  @Test
  fun theFeelingOfHerReplyShowsBeforeItsSound() {
    val orb = Orb(5).stay(state("thinking"), 3_000)
    orb.stay(state("thinking", MilimRig.Felt("sorry", orb.now, reply = true)), 300)
    val face = orb.rig.face
    assertTrue(face in table.feelings.getValue("sorry"))
    assertEquals(face, orb.stay(say("sorry", 1), 500).rig.face)
  }

  @Test
  fun whatHeSaidShowsAndThenSheThinksOn() {
    val orb = Orb(6).stay(state("thinking"), 3_000)
    val felt = MilimRig.Felt("sad", orb.now, reply = false)
    assertTrue(orb.stay(state("thinking", felt), 200).rig.face in table.feelings.getValue("sad"))
    assertTrue(orb.stay(state("thinking", felt), table.timing.react + 100).rig.face in table.states.getValue("thinking"))
  }

  @Test
  fun aFaceStaysLongEnoughToBeRead() {
    val orb = Orb(7).stay(state("listening"), 9_000)
    orb.worn.clear()
    val feelings = listOf("joke", "worried", "proud", "sad", "excited")
    for (i in 0 until 40) orb.stay(say(feelings[i % 5], i), 400)
    orb.worn.drop(1).zipWithNext().forEach { (a, b) -> assertTrue("${a.first} was up ${b.second - a.second} ms", b.second - a.second >= table.timing.hold) }
  }

  @Test
  fun eachStretchOfAClipHasItsFeeling() {
    val track = listOf(0f to "sorry", 0.5f to "hopeful")
    assertEquals("sorry" to 0, MilimRig.saying(track, 0.2f))
    assertEquals("hopeful" to 1, MilimRig.saying(track, 0.9f))
    assertEquals("" to 0, MilimRig.saying(emptyList(), 0.9f))
  }

  @Test
  fun aLineWithoutItsFeelingsKeepsTheOneSheIsIn() {
    val orb = Orb(8).stay(say("sorry", 1), 3_000)
    val face = orb.rig.face
    assertEquals(face, orb.stay(say("", 1), 3_000).rig.face)
  }
}
