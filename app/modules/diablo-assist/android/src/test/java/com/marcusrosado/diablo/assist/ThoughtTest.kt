package com.marcusrosado.diablo.assist

import org.json.JSONArray
import org.junit.Assert.assertEquals
import org.junit.Test

class ThoughtTest {
  /** The same lines the desk is held to (tests/test_phone_endturn.py). */
  @Test
  fun theWordsAreReadTheWayTheDeskReadsThem() {
    val cases = JSONArray(javaClass.classLoader!!.getResource("endturn.json")!!.readText())
    for (i in 0 until cases.length()) {
      val case = cases.getJSONObject(i)
      val text = case.getString("text")
      assertEquals("open: $text", case.getBoolean("open"), Thought.open(text))
      assertEquals("command: $text", case.getBoolean("command"), Thought.command(text))
    }
  }

  @Test
  fun aLineIsItsWordsWhateverItsMarks() {
    assertEquals(Thought.key("Lights off, please."), Thought.key("lights  off please"))
    assertEquals("それは 猫", Thought.key("それは、猫。"))
  }
}
