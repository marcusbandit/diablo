package com.marcusrosado.diablo.assist

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ToldTest {
  private fun reply(text: String, rest: String? = null) = HubLink.Reply(text, asks = false, rest = rest)

  private fun Told.left(text: String, rest: String? = null) = rest(reply(text, rest), text).first

  @Test
  fun anAnswerIsSaidAsItComesAndThenWhatIsLeft() {
    val told = Told()
    assertEquals("One moment.", told.take("One moment.", opening = true))
    assertFalse(told.real)
    assertEquals("Yes.", told.take("Yes."))
    assertEquals("Yes.", told.take("Yes."))
    assertEquals("Yes. Yes.", told.text)
    assertEquals("It is late.", told.left("Yes. Yes. It is late.", rest = "It is late."))
  }

  @Test
  fun whatWasSaidIsNotSaidAgainWhenTheHubSendsTheStoredReply() {
    val told = Told()
    val long = "The first train leaves at seven, the second one leaves at eight"
    told.take("$long,")
    told.take("and the last one at nine.")
    told.take("Bring the ticket.")
    told.take("Bring a coat.")
    told.again()
    val whole = "$long, and the last one at nine.\n\n1. Bring the ticket\n2. Bring a coat\n\n## Later\n\nCall me from the platform."
    assertEquals("Call me from the platform.", told.left(whole))
  }

  @Test
  fun aSentenceSaidHalfGoesOnWhereItStopped() {
    val told = Told()
    told.take("The first train leaves at seven,")
    told.again()
    assertEquals("the second one leaves at eight.", told.left("The first train leaves at seven, the second one leaves at eight."))
  }

  @Test
  fun anAnswerWrittenAnewSkipsWhatWasSaid() {
    val told = Told()
    told.take("One moment.", opening = true)
    told.take("The kitchen is dark.")
    told.take("So is the hall.")
    told.again()
    assertEquals("", told.take("Let me look.", opening = true))
    assertEquals("", told.take("The kitchen is dark."))
    assertEquals("Good night.", told.left("The kitchen is dark. So is the hall. Good night.", rest = "So is the hall. Good night."))
    assertEquals("The porch is lit.", told.take("The porch is lit."))
  }

  @Test
  fun theNextTurnSilencesTheLast() {
    val order = ArrayList<Int>()
    lateinit var turns: Turns
    turns = Turns { order.add(turns.now) }
    assertEquals(1, turns.next())
    assertEquals(2, turns.next())
    assertEquals(listOf(0, 1), order)
  }

  @Test
  fun aBusyCodecIsWaitedForUntilItsLastPiece() {
    var now = 0L
    fun drained(vararg steps: Out): Boolean {
      val left = ArrayDeque(steps.toList())
      return toTheLast(1_000, { now }) {
        now += 50
        left.removeFirstOrNull() ?: Out.NOTHING
      }
    }
    assertTrue(drained(Out.SOME, Out.NOTHING, Out.NOTHING, Out.SOME, Out.LAST))
    now = 0
    assertFalse(drained(Out.SOME))
    assertTrue("$now", now in 1_000L..1_100L)
  }
}
