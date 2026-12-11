package com.marcusrosado.diablo.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.random.Random

class FaceRigTest {
  private fun run(rig: FaceRig, mood: FaceMood, ms: Long, level: (Long) -> Float?, each: (Long) -> Unit = {}) {
    var t = 0L
    while (t <= ms) {
      rig.step(t, mood, level(t))
      each(t)
      t += 16
    }
  }

  @Test
  fun speakingMovesTheMouthThroughShapes() {
    val rig = FaceRig(Random(1))
    val shapes = HashSet<String>()
    run(rig, FaceMood.SPEAKING, 3_000, { t -> if ((t / 200) % 2 == 0L) 0.9f else 0.4f }) { shapes += rig.mouth }
    assertTrue("shapes seen: $shapes", shapes.size >= 3)
    assertTrue(shapes.contains("open"))
  }

  @Test
  fun silenceBetweenWordsClosesTheMouth() {
    val rig = FaceRig(Random(2))
    run(rig, FaceMood.SPEAKING, 500, { 0.9f })
    rig.step(520, FaceMood.SPEAKING, 0f)
    assertEquals("rest", rig.mouth)
  }

  @Test
  fun aShapeHoldsWhileTheVoiceJumpsBetweenLoudnesses() {
    val rig = FaceRig(Random(8))
    var last = ""
    var lastTake = 0
    var changedAt = -1_000L
    var t = 0L
    while (t <= 3_000) {
      rig.step(t, FaceMood.SPEAKING, if ((t / 40) % 2 == 0L) 0.2f else 0.9f)
      if (rig.mouth != last || rig.take != lastTake) {
        assertTrue("changed after ${t - changedAt} ms", t - changedAt >= 95)
        changedAt = t
        last = rig.mouth
        lastTake = rig.take
      }
      t += 8
    }
  }

  @Test
  fun unmeasuredSpeechStillBabbles() {
    val rig = FaceRig(Random(3))
    val shapes = HashSet<String>()
    run(rig, FaceMood.SPEAKING, 2_000, { null }) { shapes += rig.mouth }
    assertTrue("shapes seen: $shapes", shapes.size >= 4)
  }

  @Test
  fun idleMouthRestsAndFollowsTheEyes() {
    val rig = FaceRig(Random(4))
    var left = false
    var right = false
    run(rig, FaceMood.LISTENING, 60_000, { null }) {
      assertEquals("rest", rig.mouth)
      if (rig.eyes == "glance_left" && rig.shift == -FaceRig.SHIFT) left = true
      if (rig.eyes == "glance_right" && rig.shift == FaceRig.SHIFT) right = true
      if (rig.eyes == "wide" && rig.shift != 0f) assertTrue(kotlin.math.abs(rig.shift) <= FaceRig.SHIFT)
    }
    assertTrue("mouth followed a left glance", left)
    assertTrue("mouth followed a right glance", right)
  }

  @Test
  fun speakingKeepsTheMouthCentred() {
    val rig = FaceRig(Random(5))
    run(rig, FaceMood.SPEAKING, 20_000, { 0.5f }) { assertEquals(0f, rig.shift) }
  }

  @Test
  fun heBlinksAndBoils() {
    val rig = FaceRig(Random(6))
    val frames = HashSet<Int>()
    var blinked = false
    run(rig, FaceMood.LISTENING, 7_000, { null }) {
      frames += rig.frame
      if (rig.eyes == "closed") blinked = true
    }
    assertTrue(blinked)
    assertEquals(FaceRig.FRAMES, frames.size)
  }

  @Test
  fun nextChangeIsSoonWhileSpeaking() {
    val rig = FaceRig(Random(7))
    val next = rig.step(1_000, FaceMood.SPEAKING, 0.5f)
    assertTrue(next - 1_000 in 1..40)
  }

  @Test
  fun atRestHeSleepsAndBoilsSlowly() {
    val rig = FaceRig(Random(9))
    var changes = 0
    var last = rig.frame
    run(rig, FaceMood.RESTING, 7_000, { null }) {
      assertEquals("asleep", rig.whole)
      assertEquals("rest", rig.mouth)
      if (rig.frame != last) {
        changes++
        last = rig.frame
      }
    }
    assertTrue("frames changed $changes times", changes in 9..11)
  }

  @Test
  fun awakeHeIsAssembled() {
    val rig = FaceRig(Random(10))
    rig.step(0, FaceMood.RESTING, null)
    rig.step(16, FaceMood.LISTENING, null)
    assertEquals(null, rig.whole)
    assertEquals("wide", rig.eyes)
  }

  @Test
  fun wakingBoilsAtOnce() {
    val rig = FaceRig(Random(11))
    rig.step(0, FaceMood.RESTING, null)
    val frame = rig.frame
    val next = rig.step(100, FaceMood.LISTENING, null)
    assertTrue("next change in ${next - 100} ms", next - 100 <= 250)
    rig.step(350, FaceMood.LISTENING, null)
    assertTrue(rig.frame != frame)
  }

  @Test
  fun heldStillHeBoilsSlowly() {
    val rig = FaceRig(Random(12))
    rig.step(0, FaceMood.TROUBLE, null, slow = true)
    var frames = 0
    var last = rig.frame
    var t = 16L
    while (t <= 7_000) {
      rig.step(t, FaceMood.TROUBLE, null, slow = true)
      if (rig.frame != last) { frames++; last = rig.frame }
      t += 16
    }
    assertTrue("frames changed $frames times", frames in 9..10)
  }
}
