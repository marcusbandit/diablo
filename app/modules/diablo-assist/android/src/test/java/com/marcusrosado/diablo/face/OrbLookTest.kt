package com.marcusrosado.diablo.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class OrbLookTest {
  private fun near(want: Int, got: Int) {
    for (shift in intArrayOf(16, 8, 0)) {
      val w = want shr shift and 0xFF
      val g = got shr shift and 0xFF
      assertTrue("want %06x got %06x".format(want and 0xFFFFFF, got and 0xFFFFFF), abs(w - g) <= 2)
    }
  }

  @Test
  fun lighterMatchesQt() {
    near(0x8F9EAF, OrbLook.lighter(OrbLook.ASLEEP, 1.7f))
    near(0xA3DBFF, OrbLook.lighter(OrbLook.LISTENING, 1.25f))
    near(0xFFB47F, OrbLook.lighter(OrbLook.THINKING, 1.25f))
    near(0x8BF5C0, OrbLook.lighter(OrbLook.SPEAKING, 1.25f))
    near(0xFF9F8A, OrbLook.lighter(OrbLook.ALARM, 1.25f))
    near(0xB79FFF, OrbLook.horns("diablo"))
    near(0xFF90BE, OrbLook.horns("milim"))
  }

  @Test
  fun bobIsASine() {
    assertEquals(0f, OrbLook.bob(0f), 1e-4f)
    assertEquals(2.5f, OrbLook.bob(0.85f), 1e-3f)
    assertEquals(-2.5f, OrbLook.bob(2.55f), 1e-3f)
    assertEquals(0f, OrbLook.bob(3.4f), 1e-3f)
  }

  @Test
  fun theBobResumesWhereItStopped() {
    val clock = BobClock()
    assertEquals(1f, clock.at(1f, still = false), 0f)
    assertEquals(2f, clock.at(2f, still = true), 0f)
    assertEquals(2f, clock.at(40f, still = true), 0f)
    assertEquals(2f, clock.at(40f, still = false), 0f)
    assertEquals(3f, clock.at(41f, still = false), 0f)
  }

  @Test
  fun aBreathBegunIsFinished() {
    val m = OrbMotion()
    m.step(0, FaceMood.LISTENING)
    m.step(900, FaceMood.LISTENING)
    assertEquals(1.15f, m.pulse, 1e-3f)
    assertTrue(m.step(1_000, FaceMood.THINKING))
    assertTrue(m.pulse > 1f)
    m.step(1_800, FaceMood.THINKING)
    assertEquals(1f, m.pulse, 1e-3f)
    m.step(2_000, FaceMood.THINKING)
    assertEquals(1f, m.pulse, 0f)
    assertFalse(m.step(2_400, FaceMood.THINKING))
  }

  @Test
  fun waking() {
    val m = OrbMotion()
    m.step(0, FaceMood.RESTING)
    assertEquals(OrbLook.DISC_ASLEEP, m.disc, 0f)
    assertEquals(0f, m.glow, 0f)
    m.step(100, FaceMood.SPEAKING)
    m.step(260, FaceMood.SPEAKING)
    assertTrue("overshoots", m.disc > OrbLook.DISC_AWAKE)
    m.step(400, FaceMood.SPEAKING)
    assertEquals(OrbLook.DISC_AWAKE, m.disc, 1e-3f)
    assertEquals(1f, m.glow, 0f)
    assertEquals(OrbLook.SPEAKING, m.ring)
  }

  @Test
  fun theHazeAroundMilimIsDeeperThanWhatSheIsDoing() {
    // Qt.hsva(h, s * 1.7, v * 0.8) of the listening blue and the resting grey, as presence/MilimHead.qml works it out.
    assertEquals(0xFF367DAA.toInt(), OrbLook.haze(OrbLook.LISTENING))
    assertEquals(0xFF798693.toInt(), OrbLook.haze(OrbLook.HER_REST))
    assertEquals(OrbLook.HER_REST, OrbLook.herHue(FaceMood.RESTING))
  }
}
