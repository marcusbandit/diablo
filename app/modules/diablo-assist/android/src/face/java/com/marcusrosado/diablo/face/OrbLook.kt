package com.marcusrosado.diablo.face

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * The desktop orb's look and motion (presence/Orb.qml and presence/Style.qml), in the orb's own
 * units: one unit is one pixel of the 56 px disc on the desk. A view scales them to its size.
 */
object OrbLook {
  const val DISC_AWAKE = 56f
  const val DISC_ASLEEP = 46f
  const val GLOW = 30f
  const val FACE_SCALE = 1.7f
  const val RING = 3f
  const val BORDER = 1f
  const val GAP = 3.5f
  const val BOB = 2.5f
  const val BOB_PERIOD_S = 3.4f

  const val ASLEEP = 0xFF545D67.toInt()
  const val LISTENING = 0xFF7FB3D4.toInt()
  const val THINKING = 0xFFE0915A.toInt()
  const val SPEAKING = 0xFF6FC49A.toInt()
  const val ALARM = 0xFFFF6B4A.toInt()
  const val DIABLO = 0xFFA58BF5.toInt()
  const val MILIM = 0xFFF07FAE.toInt()

  /** Milim's head is wider than his disc: her hair from one pigtail to the other, in the same units. */
  const val HER_REACH = 81f
  /** Around her outline: the grey she rests in, and how much deeper the haze is than the rim inside it. */
  const val HER_REST = 0xFFA5AEB8.toInt()
  const val RIM_LIGHT = 1.25f
  const val HAZE_SATURATION = 1.7f
  const val HAZE_VALUE = 0.8f
  const val HAZE_STRENGTH = 1.33f
  const val HAZE_LOW = 0.6f

  fun awake(mood: FaceMood) = mood != FaceMood.RESTING

  /** What he is doing, one colour each, as the orb's hue. */
  fun hue(mood: FaceMood): Int = when (mood) {
    FaceMood.RESTING -> ASLEEP
    FaceMood.LISTENING -> LISTENING
    FaceMood.THINKING -> THINKING
    FaceMood.SPEAKING -> SPEAKING
    FaceMood.TROUBLE -> ALARM
  }

  /** What Milim is doing, the colour all the way around her. */
  fun herHue(mood: FaceMood): Int = if (mood == FaceMood.RESTING) HER_REST else hue(mood)

  /** The haze around her, deeper and more saturated than the rim, so her state reads on a white screen too. */
  fun haze(hue: Int): Int {
    val top = max(hue shr 16 and 0xFF, max(hue shr 8 and 0xFF, hue and 0xFF)).coerceAtLeast(1).toFloat()
    val low = min(hue shr 16 and 0xFF, min(hue shr 8 and 0xFF, hue and 0xFF))
    val grown = min(HAZE_SATURATION, if (top > low) top / (top - low) else HAZE_SATURATION)
    fun ch(shift: Int) = (top * HAZE_VALUE * (1f - (1f - (hue shr shift and 0xFF) / top) * grown)).roundToInt().coerceIn(0, 255)
    return (0xFF shl 24) or (ch(16) shl 16) or (ch(8) shl 8) or ch(0)
  }

  /** The face's ink: the hue lightened, more while he sleeps. */
  fun ink(mood: FaceMood): Int = lighter(hue(mood), if (awake(mood)) 1.25f else 1.7f)

  /** The horns over his face while he is awake, in the colour of who is on. */
  fun horns(persona: String?): Int = lighter(if (persona == "milim") MILIM else DIABLO, 1.1f)

  /** The disc's fill: near black, more see-through while he sleeps. */
  fun disc(mood: FaceMood): Int = argb(if (awake(mood)) 0.94f else 0.7f, 0.06f, 0.07f, 0.08f)

  /** The resting bob, as the phone's bubble always had it: a sine 2.5 units high, once every 3.4 seconds. */
  fun bob(seconds: Float): Float = sin(seconds * 2f * PI.toFloat() / BOB_PERIOD_S) * BOB

  /** QColor::lighter: brighter in HSV value, and paler once the value runs out. */
  fun lighter(color: Int, factor: Float): Int {
    val a = color ushr 24 and 0xFF
    val r = color shr 16 and 0xFF
    val g = color shr 8 and 0xFF
    val b = color and 0xFF
    val hi = max(r, max(g, b))
    val lo = min(r, min(g, b))
    val d = hi - lo
    var h = when {
      d == 0 -> 0f
      hi == r -> 60f * (((g - b).toFloat() / d) % 6f)
      hi == g -> 60f * ((b - r).toFloat() / d + 2f)
      else -> 60f * ((r - g).toFloat() / d + 4f)
    }
    if (h < 0f) h += 360f
    var s = if (hi == 0) 0f else d * 255f / hi
    var v = hi * factor
    if (v > 255f) {
      s -= v - 255f
      if (s < 0f) s = 0f
      v = 255f
    }
    val sv = s / 255f
    val vv = v / 255f
    val c = vv * sv
    val x = c * (1f - kotlin.math.abs((h / 60f) % 2f - 1f))
    val m = vv - c
    val (rf, gf, bf) = when ((h / 60f).toInt() % 6) {
      0 -> Triple(c, x, 0f)
      1 -> Triple(x, c, 0f)
      2 -> Triple(0f, c, x)
      3 -> Triple(0f, x, c)
      4 -> Triple(x, 0f, c)
      else -> Triple(c, 0f, x)
    }
    return (a shl 24) or (((rf + m) * 255f).roundToInt() shl 16) or (((gf + m) * 255f).roundToInt() shl 8) or ((bf + m) * 255f).roundToInt()
  }

  fun withAlpha(color: Int, alpha: Float): Int = ((alpha.coerceIn(0f, 1f) * 255f).roundToInt() shl 24) or (color and 0xFFFFFF)

  fun mix(from: Int, to: Int, t: Float): Int {
    val u = t.coerceIn(0f, 1f)
    fun ch(shift: Int) = ((from shr shift and 0xFF) + ((to shr shift and 0xFF) - (from shr shift and 0xFF)) * u).roundToInt()
    return (ch(24) shl 24) or (ch(16) shl 16) or (ch(8) shl 8) or ch(0)
  }

  private fun argb(a: Float, r: Float, g: Float, b: Float) =
    ((a * 255f).roundToInt() shl 24) or ((r * 255f).roundToInt() shl 16) or ((g * 255f).roundToInt() shl 8) or (b * 255f).roundToInt()
}

/**
 * The orb's transitions between states, stepped by the clock the way Orb.qml's Behaviors run: the
 * disc grows with a slight overshoot in 220 ms, the glow and the face fade in 200 ms, the ring's
 * colour crosses in 200 ms, and the glow breathes while he listens (to 1.15 and back in 1.8 s)
 * and quickens while he speaks (to 1.22 and back in 0.52 s), always finishing the breath it began.
 */
class OrbMotion {
  var disc = OrbLook.DISC_ASLEEP
    private set
  var glow = 0f
    private set
  var face = 0.85f
    private set
  var ring = OrbLook.ASLEEP
    private set
  var pulse = 1f
    private set
  /** How far into its breath the glow is, 0 to 1, and the colour around Milim, crossing like the ring's. */
  var breath = 0f
    private set
  var around = OrbLook.HER_REST
    private set

  private var mood: FaceMood? = null
  private var discFrom = disc
  private var discAt = Long.MIN_VALUE / 2
  private var glowFrom = glow
  private var faceFrom = face
  private var fadeAt = Long.MIN_VALUE / 2
  private var ringFrom = ring
  private var ringTo = ring
  private var aroundFrom = around
  private var aroundTo = around
  private var ringAt = Long.MIN_VALUE / 2
  private var pulseAt = 0L
  private var pulseMood: FaceMood? = null

  private var lit = false

  /**
   * Moves the orb on to `now`; true while something still changes on its own. `lit` keeps the disc its
   * waking size and the face bright for a little while after the last word, while the glow goes.
   */
  fun step(now: Long, m: FaceMood, lit: Boolean = OrbLook.awake(m)): Boolean {
    val was = this.lit
    this.lit = lit
    if (mood == null) {
      mood = m
      disc = target()
      discFrom = disc
      glow = if (OrbLook.awake(m)) 1f else 0f
      glowFrom = glow
      face = if (lit) 1f else 0.85f
      faceFrom = face
      ring = OrbLook.hue(m)
      ringFrom = ring
      ringTo = ring
      around = OrbLook.herHue(m)
      aroundFrom = around
      aroundTo = around
    } else if (m != mood || lit != was) {
      if (lit != was) {
        discFrom = disc
        discAt = now
      }
      if (lit != was || OrbLook.awake(m) != OrbLook.awake(mood!!)) {
        glowFrom = glow
        faceFrom = face
        fadeAt = now
      }
      if (m != mood) {
        ringFrom = ring
        ringTo = OrbLook.hue(m)
        aroundFrom = around
        aroundTo = OrbLook.herHue(m)
        ringAt = now
      }
      mood = m
    }
    val awake = OrbLook.awake(m)

    val dt = ((now - discAt).toFloat() / DISC_MS).coerceIn(0f, 1f)
    disc = discFrom + (target() - discFrom) * outBack(dt)
    val ft = ((now - fadeAt).toFloat() / FADE_MS).coerceIn(0f, 1f)
    glow = glowFrom + ((if (awake) 1f else 0f) - glowFrom) * ft
    face = faceFrom + ((if (lit) 1f else 0.85f) - faceFrom) * ft
    val rt = ((now - ringAt).toFloat() / FADE_MS).coerceIn(0f, 1f)
    ring = OrbLook.mix(ringFrom, ringTo, rt)
    around = OrbLook.mix(aroundFrom, aroundTo, rt)

    val wants = m == FaceMood.LISTENING || m == FaceMood.SPEAKING
    if (pulseMood == null && wants) {
      pulseMood = m
      pulseAt = now
    }
    pulseMood?.let { p ->
      val into = now - pulseAt
      val cycle = cycleOf(p)
      if (into >= cycle) {
        if (wants) {
          pulseMood = m
          pulseAt = now - into % cycle
        } else {
          pulseMood = null
        }
      }
    }
    val breathing = pulseMood != null
    breath = pulseMood?.let { (1f - cos((now - pulseAt).toFloat() / cycleOf(it) * 2f * PI.toFloat())) / 2f } ?: 0f
    pulse = pulseMood?.let { p ->
      val peak = if (p == FaceMood.SPEAKING) 1.22f else 1.15f
      1f + (peak - 1f) * breath
    } ?: 1f
    return breathing || dt < 1f || ft < 1f || rt < 1f
  }

  private fun cycleOf(m: FaceMood) = if (m == FaceMood.SPEAKING) SPEAK_MS else LISTEN_MS

  private fun target() = if (lit) OrbLook.DISC_AWAKE else OrbLook.DISC_ASLEEP

  private fun outBack(t: Float): Float {
    val s = 1.70158f
    val u = t - 1f
    return u * u * ((s + 1f) * u + s) + 1f
  }

  companion object {
    const val DISC_MS = 220f
    const val FADE_MS = 200f
    const val LISTEN_MS = 1_800L
    const val SPEAK_MS = 520L
  }
}

/** The bob's own clock: it stops while he holds still and picks up where it stopped, so he never jumps. */
class BobClock {
  private var paused = 0f
  private var since = -1f

  fun at(live: Float, still: Boolean): Float {
    if (still) {
      if (since < 0f) since = live
      return since - paused
    }
    if (since >= 0f) {
      paused += live - since
      since = -1f
    }
    return live - paused
  }
}
