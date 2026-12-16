package com.marcusrosado.diablo.assist

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class ClipsTest {
  private var made = 0
  private fun clip() = byteArrayOf((++made).toByte())

  @Test
  fun theSameWordsInTheSameVoiceAreMadeOnce() {
    val clips = Clips()
    val first = clips.of("diablo", "What is it?", ::clip)
    assertArrayEquals(first, clips.of("diablo", "What is it?", ::clip))
    clips.of("milim", "What is it?", ::clip)
    assertEquals(2, made)
  }

  @Test
  fun aFailedMakeKeepsNothingAndTheOldestGivesWay() {
    val clips = Clips(2)
    assertThrows(IllegalStateException::class.java) { clips.of(null, "one") { error("no hub") } }
    clips.of(null, "one", ::clip)
    clips.of(null, "two", ::clip)
    clips.of(null, "three", ::clip)
    clips.of(null, "one", ::clip)
    assertEquals(4, made)
  }
}
