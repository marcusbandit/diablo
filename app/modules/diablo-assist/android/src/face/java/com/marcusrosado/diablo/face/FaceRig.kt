package com.marcusrosado.diablo.face

import kotlin.math.max
import kotlin.math.min
import kotlin.random.Random

/** What he is doing, as far as his face cares. */
enum class FaceMood { RESTING, LISTENING, THINKING, SPEAKING, TROUBLE }

/**
 * His face the way the desktop orb builds it (presence/Orb.qml): the horns, his eyes and his mouth,
 * each one of Marcus's drawings, boiling, blinking and glancing. While he speaks the mouth follows
 * the loudness of his voice; otherwise it rests and drifts after his eyes when he glances aside.
 * At rest he is asleep, the one whole drawing that boils slowly and never blinks, as on the desk.
 * Every face on the phone steps one of these, so they all move alike.
 */
class FaceRig(private val random: Random = Random.Default) {
  private class Look(val eyes: String, val glances: List<String>)

  var frame = 1
    private set
  var eyes = "neutral"
    private set
  var mouth = "rest"
    private set
  var take = 1
    private set
  var shift = 0f
    private set
  /** A whole drawing shown instead of the horns, eyes and mouth, or null while he is assembled. */
  var whole: String? = null
    private set

  private var phase: FaceMood? = null
  private var nextBoil = 0L
  private var blinkUntil = 0L
  private var nextBlink = 0L
  private var glance: String? = null
  private var glanceUntil = 0L
  private var nextGlance = 0L
  private var nextMouth = 0L
  private var band = -1
  private var shiftFrom = 0f
  private var shiftTo = 0f
  private var glideAt = 0L

  /** Moves him on to `now` and says when he next changes. `level` is his voice's loudness, null when it is not measured. */
  fun step(now: Long, p: FaceMood, level: Float?, slow: Boolean = false): Long {
    if (p != phase) {
      phase = p
      glance = null
      nextGlance = now + gap(GLANCE_MS, GLANCE_SPREAD)
      nextBlink = now + gap(BLINK_MS, BLINK_SPREAD)
      nextMouth = 0L
      band = -1
      nextBoil = min(nextBoil, now + BOIL_MS)
      glide(0f, now, animate = false)
    }
    whole = WHOLE[p]
    if (now >= nextBoil) {
      frame = other(frame, FRAMES)
      nextBoil = now + if (whole != null || slow) SLOW_BOIL_MS else BOIL_MS
    }
    if (whole != null) {
      eyes = "neutral"
      mouth = "rest"
      glance = null
      shift = 0f
      return max(nextBoil, now + 1)
    }
    val look = LOOKS.getValue(p)
    if (now >= nextBlink) {
      blinkUntil = now + BLINK_SHUT_MS
      nextBlink = now + gap(BLINK_MS, BLINK_SPREAD)
    }
    if (glance != null && now >= glanceUntil) {
      glance = null
      glide(0f, now, animate = true)
    }
    if (glance == null && now >= nextGlance) {
      nextGlance = now + gap(GLANCE_MS, GLANCE_SPREAD)
      if (look.glances.isNotEmpty() && random.nextFloat() >= GLANCE_SKIP) {
        val g = look.glances[random.nextInt(look.glances.size)]
        glance = g
        glanceUntil = now + gap(GLANCE_HOLD_MS, GLANCE_HOLD_SPREAD)
        if (p != FaceMood.SPEAKING) glide(follow(g), now, animate = true)
      }
    }
    eyes = if (now < blinkUntil) "closed" else glance ?: look.eyes

    if (p == FaceMood.SPEAKING) {
      val b = bandOf(level)
      if (now >= nextMouth || (b != band && (b == 0 || band <= 0))) {
        band = b
        val next = shapeFor(b)
        take = other(take, TAKES)
        mouth = next
        nextMouth = now + gap(MOUTH_MS, MOUTH_SPREAD)
      }
    } else {
      mouth = "rest"
    }

    val t = ((now - glideAt).toFloat() / GLIDE_MS).coerceIn(0f, 1f)
    val eased = 1f - (1f - t) * (1f - t) * (1f - t)
    shift = shiftFrom + (shiftTo - shiftFrom) * eased

    var next = min(nextBoil, nextBlink)
    if (now < blinkUntil) next = min(next, blinkUntil)
    next = min(next, if (glance != null) glanceUntil else nextGlance)
    if (p == FaceMood.SPEAKING) next = min(next, min(nextMouth, now + LEVEL_MS))
    if (t < 1f) next = min(next, now + FRAME_MS)
    return max(next, now + 1)
  }

  private fun glide(to: Float, now: Long, animate: Boolean) {
    shiftFrom = if (animate) shift else to
    shiftTo = to
    glideAt = if (animate) now else now - GLIDE_MS
    if (!animate) shift = to
  }

  private fun shapeFor(b: Int): String {
    val options = SHAPES[b]
    if (options.size == 1) return options[0]
    var next = options[random.nextInt(options.size)]
    if (next == mouth) next = options.firstOrNull { it != mouth } ?: next
    return next
  }

  private fun other(current: Int, count: Int): Int {
    var n = 1 + random.nextInt(count - 1)
    if (n >= current) n += 1
    return n
  }

  private fun gap(base: Long, spread: Long) = base + random.nextLong(spread)

  companion object {
    const val FRAMES = 4
    const val TAKES = 3
    private const val BOIL_MS = 250L
    private const val SLOW_BOIL_MS = 700L
    private const val BLINK_MS = 2_000L
    private const val BLINK_SPREAD = 4_000L
    private const val BLINK_SHUT_MS = 130L
    private const val GLANCE_MS = 1_800L
    private const val GLANCE_SPREAD = 3_200L
    private const val GLANCE_HOLD_MS = 500L
    private const val GLANCE_HOLD_SPREAD = 600L
    private const val GLANCE_SKIP = 0.35f
    private const val MOUTH_MS = 95L
    private const val MOUTH_SPREAD = 50L
    private const val LEVEL_MS = 40L
    private const val GLIDE_MS = 220L
    private const val FRAME_MS = 16L
    const val SHIFT = 0.025f

    private val LOOKS = mapOf(
      FaceMood.LISTENING to Look("wide", listOf("expectant", "glance_left", "glance_right")),
      FaceMood.THINKING to Look("thinking", listOf("glance_left", "glance_right", "judging")),
      FaceMood.SPEAKING to Look("neutral", listOf("happy", "relaxed")),
      FaceMood.TROUBLE to Look("sorry", emptyList()),
    )

    private val WHOLE = mapOf(FaceMood.RESTING to "asleep")

    private val SHAPES = listOf(
      listOf("rest"),
      listOf("mid", "h", "l", "fv"),
      listOf("mid", "ee", "l", "open"),
      listOf("open", "oo", "open", "ee"),
      listOf("open", "mid", "ee", "oo", "l", "rest", "mid", "open"),
    )

    fun bandOf(level: Float?): Int = when {
      level == null -> 4
      level < 0.08f -> 0
      level < 0.3f -> 1
      level < 0.6f -> 2
      else -> 3
    }

    /** How far the mouth drifts after a glance, as a share of the face: about half as far as the pupils. */
    fun follow(glance: String?): Float = when (glance) {
      "glance_left" -> -SHIFT
      "glance_right" -> SHIFT
      else -> 0f
    }

  }
}
