package com.marcusrosado.diablo.assist

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ReelTest {
  private val rate = 1_000

  private fun loud(ms: Int, level: Int = 5_000) = ShortArray(ms) { level.toShort() }

  private fun still(ms: Int) = ShortArray(ms) { if (it % 2 == 0) 40 else -40 }

  private fun sound(words: String, vararg parts: ShortArray, over: Boolean = true) = Sound(words, rate).apply {
    parts.forEach { add(it) }
    if (over) finish()
  }

  private fun Reel.all(): ShortArray {
    var out = ShortArray(0)
    val some = ShortArray(20)
    while (true) {
      val count = next(some)
      if (count <= 0) return out
      out += some.copyOf(count)
    }
  }

  @Test
  fun aLineStartsAtItsFirstSoundAndEndsRightAfterItsLast() {
    val reel = Reel(rate)
    reel.add(sound("one", still(300), loud(200), still(100), loud(50), still(900)))
    reel.end()
    val out = reel.all()
    assertEquals(20 + 200 + 100 + 50 + 80, out.size)
    assertEquals(450L, reel.said)
    assertEquals(-1, reel.next(ShortArray(20)))
  }

  @Test
  fun linesFollowEachOtherWithABreathAndTheFaceKnowsWhichOneSounds() {
    val reel = Reel(rate)
    val one = sound("one", loud(100)).apply { felt = listOf(0f to "happy") }
    val two = sound("two, longer", loud(200))
    reel.add(one)
    reel.add(two)
    reel.end()
    assertEquals(100 + 160 + 200, reel.all().size)
    assertEquals(one, reel.place(50)!!.sound)
    assertNull(reel.place(150))
    assertEquals(two to 40, reel.place(300)!!.let { it.sound to it.at })
    assertEquals(listOf(1, 1, 2), listOf(0L, 200L, 260L).map(reel::started))
    assertEquals(1f, reel.share(460), 0.001f)
    assertEquals((3 + 11 * 0.5f) / 14, reel.share(360), 0.001f)
  }

  @Test
  fun aLineIsPlayedWhileItComesAndKeepsItsPlaceWhenTheSoundRunsDry() {
    val reel = Reel(rate)
    val sound = sound("a line", loud(100), over = false)
    reel.add(sound)
    assertEquals(100, reel.all().size)
    assertEquals(0, reel.next(ShortArray(20)))
    reel.skip(40)
    sound.add(loud(100, 9_000))
    assertEquals(100, reel.all().size)
    assertEquals(150, reel.place(190)!!.at)
    assertNull(reel.place(120))
    sound.add(still(50))
    sound.finish()
    reel.end()
    assertEquals(50, reel.all().size)
    assertEquals(290L, reel.said)
    assertEquals(1, reel.started(290))
  }

  @Test
  fun silenceThatWasPlayedAlreadyIsNotAddedToTheBreath() {
    val reel = Reel(rate)
    reel.add(sound("one", loud(100)))
    reel.all()
    reel.skip(500)
    reel.add(sound("two", loud(100)))
    assertEquals(100, reel.all().size)
    assertEquals(0, reel.place(600)!!.at)
    assertEquals(700L, reel.said)
  }

  @Test
  fun aLineThatNeverCameIsPassedOver() {
    val reel = Reel(rate)
    reel.add(Sound("lost", rate).apply { finish(false) })
    reel.add(sound("two", loud(100)))
    reel.end()
    assertEquals(100, reel.all().size)
    assertEquals(1, reel.started(0))
  }

  @Test
  fun aMouthOpensAsWideInAQuietLineAsInALoudOne() {
    val quiet = sound("q", loud(200, 1_500))
    val loud = sound("l", loud(200, 15_000), loud(100, 7_500))
    assertEquals(1f, quiet.level(100), 0.01f)
    assertEquals(1f, loud.level(100), 0.01f)
    assertEquals(0.5f, loud.level(230), 0.01f)
    assertEquals(0f, loud.level(9_999), 0f)
  }

  @Test
  fun samplesAtAnotherRateComeOutAsLong() {
    val wave = ShortArray(2_400) { (it * 10).toShort() }
    val whole = Stretch(24_000).feed(wave)
    val pieces = Stretch(24_000).let { stretch -> wave.toList().chunked(331).flatMap { stretch.feed(it.toShortArray()).toList() } }
    assertTrue(whole.size in 4_796..4_800)
    assertArrayEquals(whole, pieces.toShortArray())
    assertEquals(5.0, whole[1].toDouble(), 0.1)
  }

  private val asked = ArrayList<Pair<Lines.Piece, Sound>>()
  private val queued = ArrayList<Sound>()
  private var closed = false
  private val lines = Lines({ piece -> Sound(piece.text, rate).also { asked.add(piece to it) } }, queued::add).apply { asked = { closed = true } }

  private fun came(at: Int, whole: Boolean = true) {
    asked[at].second.apply {
      if (whole) add(loud(10))
      finish(whole)
    }
    lines.look()
  }

  @Test
  fun oneLineIsAlwaysReadyAndNoMore() {
    lines.add(Lines.Piece("One."))
    lines.add(Lines.Piece("Two."))
    lines.add(Lines.Piece("Three.", "[calm] Three."))
    assertEquals(listOf("One."), asked.map { it.first.text })
    came(0)
    assertEquals(1, asked.size)
    lines.begun(1)
    assertEquals(Lines.Piece("Two. Three.", "Two. [calm] Three."), asked[1].first)
    lines.add(Lines.Piece("Four."))
    came(1)
    lines.end()
    assertEquals(2, asked.size)
    assertFalse(closed)
    lines.begun(2)
    assertEquals(listOf("One.", "Two. Three.", "Four."), asked.map { it.first.text })
    assertTrue(closed)
    assertEquals(asked.map { it.second }, queued)
  }

  @Test
  fun aLineThatIsLostIsSteppedOverAndNoVoiceAtAllIsMute() {
    lines.add(Lines.Piece("One."))
    lines.add(Lines.Piece("Two."))
    asked[0].second.finish(false)
    assertTrue(lines.mute)
    lines.look()
    assertFalse(lines.mute)
    came(1)
    assertTrue(lines.torn)
  }

  @Test
  fun aLineOfOnlySilenceDoesNotHoldUpTheNext() {
    lines.add(Lines.Piece("One."))
    lines.add(Lines.Piece("Two."))
    lines.add(Lines.Piece("Three."))
    asked[0].second.apply {
      add(still(400))
      finish()
    }
    lines.look()
    assertEquals(listOf("One.", "Two. Three."), asked.map { it.first.text })
    val reel = Reel(rate)
    queued.forEach(reel::add)
    came(1)
    lines.add(Lines.Piece("Four."))
    assertEquals(2, asked.size)
    reel.all()
    assertEquals(1, reel.started(1))
    lines.begun(1)
    assertEquals(3, asked.size)
  }

  @Test
  fun aReplyIsSaidInPiecesThatEndWithASentence() {
    val text = "One two three. ".repeat(80).trim()
    val pieces = Spoken.pieces(text)
    assertTrue(pieces.all { it.length <= 500 && it.endsWith(".") })
    assertEquals(text, pieces.joinToString(" "))
    assertEquals("And then this!", Spoken.unsaid("It is done. \"Sure.\" And then this!", listOf("It is done.", "Sure.").flatMap(Spoken::keys)))
  }
}
