package com.marcusrosado.diablo.assist

import java.util.concurrent.CountDownLatch
import kotlin.concurrent.thread
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class ClipsTest {
  private var made = 0
  private fun clip() = byteArrayOf((++made).toByte())

  @Test
  fun theSameWordsInTheSameVoiceAreMadeOnce() {
    val clips = Clips<ByteArray>()
    val first = clips.of("diablo", "What is it?", ::clip)
    assertArrayEquals(first, clips.of("diablo", "What is it?", ::clip))
    clips.of("milim", "What is it?", ::clip)
    assertEquals(2, made)
  }

  @Test
  fun aSecondAskWhileItIsMadeWaitsForTheSameClip() {
    val clips = Clips<ByteArray>()
    val started = CountDownLatch(1)
    val finish = CountDownLatch(1)
    var first: ByteArray? = null
    var second: ByteArray? = null
    val one = thread {
      first = clips.of(null, "one") {
        started.countDown()
        finish.await()
        clip()
      }
    }
    started.await()
    val two = thread { second = clips.of(null, "one", ::clip) }
    finish.countDown()
    one.join()
    two.join()
    assertArrayEquals(first, second)
    assertEquals(1, made)
  }

  @Test
  fun aFailedMakeKeepsNothingAndTheOldestGivesWay() {
    val clips = Clips<ByteArray>(2)
    assertThrows(IllegalStateException::class.java) { clips.of(null, "one") { error("no hub") } }
    clips.of(null, "one", ::clip)
    clips.of(null, "two", ::clip)
    clips.of(null, "three", ::clip)
    clips.of(null, "one", ::clip)
    assertEquals(4, made)
  }
}
