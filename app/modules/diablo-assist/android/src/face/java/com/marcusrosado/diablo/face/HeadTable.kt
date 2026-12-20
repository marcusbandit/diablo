package com.marcusrosado.diablo.face

import org.json.JSONArray
import org.json.JSONObject

/**
 * The drawings of one head and when each is worn, from the files the desktop orb reads too
 * (faces.json and moments.json in assets/faces/milim and assets/faces/diablo): whose it is, which face has
 * its eyes shut for a blink, and how wide it is in the orb's units, from one side of the hair to the other.
 */
class HeadTable(val who: String, val lids: String, val reach: Float, val faces: Map<String, Drawn>, val timing: Timing, val feelings: Map<String, List<String>>, val moments: Map<String, List<String>>, val states: Map<String, List<String>>) {
  /** One drawing: how far the head leans, whether its eyes can blink, whether its mouth is closed lips, and the file of each part it has. */
  class Drawn(val tilt: Float, val blinks: Boolean, val shut: Boolean, private val parts: Map<String, String>) {
    fun part(name: String): String? = parts[name]
  }

  class Timing(val hold: Long, val again: Long, val react: Long, val after: Long, val quiet: Long, val rotate: LongRange, val wind: List<Pair<String, Long>>)

  companion object {
    private val SAID = setOf("tilt", "blinks", "shut")

    fun parse(who: String, faces: String, moments: String): HeadTable {
      val drawn = JSONObject(faces).let { all ->
        all.keys().asSequence().associateWith { name ->
          val one = all.getJSONObject(name)
          val parts = one.keys().asSequence().filter { it !in SAID }.associateWith { one.getString(it) }
          Drawn(one.getDouble("tilt").toFloat(), one.getBoolean("blinks"), one.getBoolean("shut"), parts)
        }
      }
      val m = JSONObject(moments)
      val head = m.getJSONObject("head")
      val t = m.getJSONObject("timing")
      val rotate = t.getJSONArray("rotate")
      val wind = t.getJSONArray("wind")
      val timing = Timing(
        t.getLong("hold"), t.getLong("again"), t.getLong("react"), t.getLong("after"), t.getLong("quiet"),
        rotate.getLong(0)..rotate.getLong(1),
        (0 until wind.length()).map { wind.getJSONArray(it).let { step -> step.getString(0) to step.getLong(1) } },
      )
      return HeadTable(who, head.getString("lids"), head.getDouble("reach").toFloat(), drawn, timing, pools(m, "feelings"), pools(m, "moments"), pools(m, "states"))
    }

    private fun pools(from: JSONObject, key: String): Map<String, List<String>> = from.getJSONObject(key).let { all ->
      all.keys().asSequence().associateWith { names(all.getJSONArray(it)) }
    }

    private fun names(list: JSONArray) = (0 until list.length()).map { list.getString(it) }
  }
}
