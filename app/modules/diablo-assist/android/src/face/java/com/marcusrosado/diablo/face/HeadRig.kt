package com.marcusrosado.diablo.face

import kotlin.math.max
import kotlin.math.min
import kotlin.random.Random

/**
 * Which drawing of her head Milim wears, or Diablo of his, and how it moves: presence/headface.js for the
 * phone, with the same rules from the same tables. Her glow says whether she listens, thinks or talks, so
 * her face shows a feeling the whole time: the one of the sentence she is saying, of what she just
 * heard, or of the moment she is in. While she talks only the mouth moves.
 * The same goes for him.
 */
class HeadRig(private val table: HeadTable, private val random: Random = Random.Default) {
  /** What `who` feels about a line it heard or is about to say; the other head never wears it. */
  class Felt(val who: String, val feeling: String, val at: Long, val reply: Boolean)

  /** What goes on: state is listening, thinking, speaking, trouble or asleep; saying and line name the stretch of the reply being said. */
  class Signal(val state: String, val saying: String = "", val line: String = "", val felt: Felt? = null)

  private class Want(val key: String, val pool: List<String>, val urgent: Boolean = false, val line: String = "", val rotates: Boolean = false, val until: Long = NEVER)

  var face = ""
    private set
  /** The shape her mouth is in while she talks, or "" for the mouth of her drawing. */
  var mouth = ""
    private set
  /** How far her head still has to swing to rest, in degrees, and how far the marks around it have popped in. */
  var swung = 0f
    private set
  var arrived = 1f
    private set
  var lidded = false
    private set
  /** Her last sentence is still on her face, so she is not put away yet. */
  var lingering = false
    private set

  val who: String get() = table.who
  val drawn: HeadTable.Drawn? get() = table.faces[face]
  /** The face whose eyes a blink borrows. */
  val lids: HeadTable.Drawn? get() = table.faces[table.lids]
  val lean: Float get() = (drawn?.tilt ?: 0f) + swung

  private var key = ""
  private var line = ""
  private var state = ""
  private var talking = false
  private var at = 0L
  private var turnAt = 0L
  private var spoke = LONG_AGO
  private var due: Want? = null
  private var down = -1L
  private var round = 0
  private val worn = HashMap<String, Int>()
  private var changedAt = LONG_AGO
  private var swingFrom = 0f
  private var quietSince = -1L

  /** Moves her on to `now` with the mouth and blink of `rig`, and says when she next changes by herself. */
  fun step(now: Long, sig: Signal, rig: FaceRig, level: Float?): Long {
    val leaned = lean
    val was = face
    val wait = choose(now, sig)
    if (face != was && was != "") {
      swingFrom = leaned - (drawn?.tilt ?: 0f)
      changedAt = now
    }
    val since = now - changedAt
    swung = swingFrom * (1f - outCubic(since / SWING_MS))
    arrived = outBack(since / ARRIVE_MS)
    lidded = drawn?.blinks == true && (rig.eyes == "closed" || since < BLINK_MS)
    lingering = now - spoke < table.timing.after
    mouth = mouthOf(now, sig, rig, level)
    var next = if (wait == NEVER) NEVER else now + wait
    if (since < ARRIVE_MS) next = min(next, now + FRAME_MS)
    if (lingering) next = min(next, spoke + table.timing.after)
    return max(next, now + 1)
  }

  private fun mouthOf(now: Long, sig: Signal, rig: FaceRig, level: Float?): String {
    if (sig.state != "speaking") {
      quietSince = -1L
      return ""
    }
    if (FaceRig.bandOf(level) != 0) {
      quietSince = -1L
      return rig.mouth
    }
    if (quietSince < 0) quietSince = now
    return if (drawn?.shut == true || now - quietSince >= table.timing.quiet) "" else "rest"
  }

  private fun want(now: Long, sig: Signal): Want? {
    val t = table.timing
    val felt = sig.felt?.takeIf { it.who == who && table.feelings.containsKey(it.feeling) && now - it.at < t.react }
    if (sig.state == "speaking") {
      // Between two clips, or while a line's feelings are still on their way, she keeps the one she is in.
      val keeps = if (talking && key.startsWith("say:")) key.removePrefix("say:") else ""
      val feeling = listOf(sig.saying, if (felt?.reply == true) felt.feeling else "", keeps).firstOrNull { table.feelings.containsKey(it) } ?: "plain"
      return Want("say:$feeling", table.feelings.getValue(feeling), urgent = !key.startsWith("say:"), line = sig.line)
    }
    if ((sig.state == "listening" || sig.state == "thinking") && felt != null && felt.at > spoke)
      return Want((if (felt.reply) "say:" else "heard:") + felt.feeling, table.feelings.getValue(felt.feeling), urgent = true, line = if (felt.reply) line else "")
    if (now - spoke < t.after) return null
    if (sig.state in ROTATES) return Want(sig.state, table.states.getValue(sig.state), rotates = true)
    return winding(now)
  }

  private fun winding(now: Long): Want {
    if (down >= 0) {
      var left = now - down
      for ((face, ms) in table.timing.wind) {
        if (left < ms) return Want("wind:$face", listOf(face), until = ms - left)
        left -= ms
      }
    }
    return Want("asleep", table.states.getValue("asleep"))
  }

  /** The face of a pool that was up the longest time ago, never the same one twice in a row when there is another. */
  private fun pick(pool: List<String>): String {
    val others = if (pool.size > 1) pool.filter { it != face } else pool
    val least = others.minOf { worn[it] ?: 0 }
    val due = others.filter { (worn[it] ?: 0) == least }
    return due[random.nextInt(due.size)]
  }

  private fun wear(now: Long, next: String) {
    val turn = table.timing.rotate
    if (next != face) at = now
    face = next
    turnAt = now + turn.first + random.nextLong(turn.last - turn.first)
    worn[next] = ++round
  }

  private fun choose(now: Long, sig: Signal): Long {
    val t = table.timing
    talking = sig.state == "speaking" && state == "speaking"
    state = sig.state
    if (sig.state == "speaking") spoke = now
    val w = want(now, sig)
    if (sig.state != "asleep") {
      down = -1L
    } else if (down < 0 && key != "" && key != "asleep" && w != null) {
      down = now
      return choose(now, sig)
    }
    val waiting = due
    due = null
    if (w == null) {
      // Her last sentence was over before its face had its turn: it is the one that stays.
      if (waiting != null) {
        key = waiting.key
        wear(now, pick(waiting.pool))
      }
      return max(1, spoke + t.after - now)
    }
    val held = at + t.hold - now
    if (face != "" && w.key != key && !w.urgent && held > 0) {
      if (w.line != "") due = w
      return held
    }
    val anew = w.line != "" && w.line != line && now - at >= t.again
    if (w.key != key || anew || (w.rotates && now >= turnAt)) {
      val stays = w.rotates && w.key != key && key in ROTATES && face in w.pool && now < turnAt
      key = w.key
      if (!stays) wear(now, pick(w.pool))
    }
    if (w.line != "") line = w.line
    val react = sig.felt?.let { it.at + t.react - now } ?: 0
    return max(1, minOf(if (w.rotates) turnAt - now else NEVER, w.until, if (react > 0) react else NEVER))
  }

  companion object {
    const val NEVER = Long.MAX_VALUE
    private const val LONG_AGO = Long.MIN_VALUE / 4
    private const val SWING_MS = 260f
    private const val ARRIVE_MS = 280f
    private const val BLINK_MS = 130L
    private const val FRAME_MS = 16L
    private val ROTATES = setOf("listening", "thinking", "trouble")

    /** The shiver of each part while the line boils: x and y in pixels of the 512 px drawing, and degrees. */
    private val BOIL = arrayOf(floatArrayOf(0f, 0f, 0f), floatArrayOf(2.2f, -1.4f, 0.5f), floatArrayOf(-1.8f, 1.6f, -0.6f), floatArrayOf(1.2f, 2f, 0.3f))

    fun boil(frame: Int, part: Int): FloatArray = BOIL[(frame + part) % BOIL.size]

    /** The feeling at `share` of a clip, from [[share, feeling], ...], and which stretch of it that is. */
    fun saying(track: List<Pair<Float, String>>, share: Float): Pair<String, Int> {
      val i = track.indexOfLast { it.first <= share }.coerceAtLeast(0)
      return (track.getOrNull(i)?.second ?: "") to i
    }

    private fun outCubic(t: Float): Float {
      val u = 1f - t.coerceIn(0f, 1f)
      return 1f - u * u * u
    }

    private fun outBack(t: Float): Float {
      val u = t.coerceIn(0f, 1f) - 1f
      return u * u * (2.70158f * u + 1.70158f) + 1f
    }
  }
}
