package com.marcusrosado.diablo.assist

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SpokenTest {
  @Test
  fun marksAndLinksAreNotRead() {
    assertEquals("Done. See the notes or the link", Spoken.words("**Done.** See [the notes](https://example.com/n) or https://example.com/x"))
  }

  @Test
  fun picturesAreNotRead() {
    assertEquals("Here it is. The last is best.", Spoken.words("Here it is. ![Sales by quarter](/tmp/chart (1).png) The last is best."))
  }

  @Test
  fun codeAndTableLinesAreNotRead() {
    val said = Spoken.words("Run this:\n```sh\nls -la\n```\n\n| Part | Price |\n|---|---|\n| Board | 310 |")
    assertTrue(said, "ls" !in said && "|" !in said && "---" !in said)
    assertTrue(said, "Run this:" in said && "Board" in said && "310" in said)
  }

  @Test
  fun aReplyOfOnlyCodeHasNothingToSay() {
    assertEquals("", Spoken.words("```\nls -la\n```"))
    assertEquals("", Spoken.words("```\nnever closed"))
  }

  @Test
  fun aLongReplyStopsAtAFullSentence() {
    assertEquals("One two three. Four five.", Spoken.upTo("One two three. Four five. Six seven eight", 30))
    assertEquals("Short.", Spoken.upTo("Short.", 30))
  }

  @Test
  fun aReplyWithinTheMarginIsReadWhole() {
    for (length in listOf(Spoken.LONG, Spoken.LONG + 1, 1700)) assertTrue("$length", Spoken.readWhole("a".repeat(length)))
    assertFalse(Spoken.readWhole("a".repeat(1701)))
  }

  @Test
  fun onlyWhatPlayedCountsAsHeard() {
    assertEquals("", Spoken.heard("one two three four", 0f))
    assertEquals("one two", Spoken.heard("one two three four", 0.6f))
    assertEquals("one two three four", Spoken.heard("one two three four", 1.4f))
  }
}
