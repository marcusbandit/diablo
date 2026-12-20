package com.marcusrosado.diablo.assist

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PorterDuffXfermode
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.PorterDuff
import android.graphics.PorterDuffColorFilter
import android.graphics.drawable.Drawable
import android.os.SystemClock
import android.util.LruCache
import android.view.View
import androidx.core.content.res.ResourcesCompat
import com.marcusrosado.diablo.face.FaceMood
import com.marcusrosado.diablo.face.BobClock
import com.marcusrosado.diablo.face.FaceRig
import com.marcusrosado.diablo.face.HeadRig
import com.marcusrosado.diablo.face.HeadTable
import com.marcusrosado.diablo.face.OrbLook
import com.marcusrosado.diablo.face.OrbMotion
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

/** The drawings for a FaceRig, tinted in the ink each draw asks for. */
internal class FaceArt(private val context: Context) {
  private val cache = HashMap<String, Drawable?>()
  private val filters = HashMap<Int, PorterDuffColorFilter>()

  /** The horns, eyes and mouth, or the whole drawing he rests in, in `ink`. */
  fun draw(canvas: Canvas, rig: FaceRig, cx: Float, cy: Float, size: Float, ink: Int, alpha: Float = 1f) {
    val half = size / 2f
    val l = (cx - half).toInt()
    val t = (cy - half).toInt()
    val r = (cx + half).toInt()
    val b = (cy + half).toInt()
    val whole = rig.whole
    if (whole != null) {
      paint(drawable("diablo_face_$whole", rig.frame), l, t, r, b, ink, alpha, canvas)
      return
    }
    paint(drawable("diablo_horns", rig.frame), l, t, r, b, ink, alpha, canvas)
    paint(drawable("diablo_eyes_${rig.eyes}", rig.frame), l, t, r, b, ink, alpha, canvas)
    val dx = (rig.shift * size).toInt()
    paint(drawable("diablo_mouth_${rig.mouth}", rig.take), l + dx, t, r + dx, b, ink, alpha, canvas)
  }

  /** Only the horns, as the persona's colour over his face or as the shape cut out of his ring. */
  fun horns(canvas: Canvas, frame: Int, cx: Float, cy: Float, size: Float, ink: Int, alpha: Float = 1f) {
    val half = size / 2f
    paint(drawable("diablo_horns", frame), (cx - half).toInt(), (cy - half).toInt(), (cx + half).toInt(), (cy + half).toInt(), ink, alpha, canvas)
  }

  private fun paint(d: Drawable?, l: Int, t: Int, r: Int, b: Int, ink: Int, alpha: Float, canvas: Canvas) {
    d ?: return
    d.colorFilter = filters.getOrPut(ink or (0xFF shl 24)) { PorterDuffColorFilter(ink or (0xFF shl 24), PorterDuff.Mode.SRC_IN) }
    d.alpha = (alpha * 255f).toInt().coerceIn(0, 255)
    d.setBounds(l, t, r, b)
    d.draw(canvas)
  }

  @SuppressLint("DiscouragedApi")
  private fun drawable(name: String, n: Int): Drawable? {
    val key = "${name}_$n"
    if (cache.containsKey(key)) return cache[key]
    val res = context.resources
    val id = res.getIdentifier("${name}_$n", "drawable", context.packageName)
      .takeIf { it != 0 } ?: res.getIdentifier("${name}_1", "drawable", context.packageName)
    val d = if (id == 0) null else ResourcesCompat.getDrawable(res, id, null)?.mutate()
    cache[key] = d
    return d
  }
}

/**
 * The drawn head of Milim or Diablo, the layers presence/Head.qml lays from back to front: the glow
 * around the outline, the hair behind and the skin, the eyes and the mouth, the hair in front, what
 * floats around the head, the eyes again faintly where hair covers them, and the eyebrows over everything.
 */
internal class HeadArt(private val context: Context) {
  private val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
  private val filters = HashMap<Int, PorterDuffColorFilter>()
  private val box = RectF()

  // Each part is kept at the size it is drawn, not the 512 px it is stored at.
  private val cache = object : LruCache<String, Bitmap>(CACHE_BYTES) {
    override fun sizeOf(key: String, value: Bitmap) = value.byteCount
  }

  fun draw(canvas: Canvas, own: HeadRig, frame: Int, take: Int, motion: OrbMotion, cx: Float, cy: Float, unit: Float) {
    val drawn = own.drawn ?: return
    val size = motion.disc * unit * OrbLook.FACE_SCALE
    val full = (OrbLook.DISC_AWAKE * unit * OrbLook.FACE_SCALE).roundToInt()
    val hair = HeadRig.boil(frame, 3)
    fun part(name: String, turn: Float, nudge: FloatArray = STILL, ink: Int? = null, alpha: Float = 1f, grown: Float = 1f) {
      val bitmap = bitmap(own.who, name, if (ink != null) (full * GLOW).roundToInt() else full) ?: return
      layer(canvas, bitmap, cx, cy, size, turn, nudge, ink, alpha, grown)
    }
    val blink = own.lidded
    val gazing = if (blink) own.lids else drawn
    fun feature(name: String, of: HeadTable.Drawn? = drawn) = of?.part(name)?.let { "${name}_${it.replace('-', '_')}" }

    val haze = OrbLook.haze(motion.around)
    val breath = 1f - (1f - OrbLook.HAZE_LOW) * motion.breath
    part("haze", own.lean, hair, haze, breath, GLOW)
    part("haze", own.lean, hair, haze, breath * (OrbLook.HAZE_STRENGTH - 1f), GLOW)
    part("rim", own.lean, hair, OrbLook.lighter(motion.around, OrbLook.RIM_LIGHT), 1f, GLOW)

    val eyeTurn = if (blink) own.lean else own.swung
    val eyeBoil = HeadRig.boil(frame, 0)
    part("back", own.lean, hair)
    feature("eyes", gazing)?.let { part(it, eyeTurn, eyeBoil) }
    val mouth = HeadRig.boil(frame, 2)
    if (own.mouth != "") part("talk_${own.mouth}_$take", own.lean, mouth) else feature("mouths")?.let { part(it, own.swung, mouth) }
    part("front", own.lean, hair)
    feature("addons")?.let { part(it, own.swung, alpha = own.arrived.coerceAtMost(1f), grown = 0.9f + 0.1f * own.arrived) }
    feature("through", gazing)?.let { part(it, eyeTurn, eyeBoil) }
    feature("brows")?.let { part(it, own.swung, HeadRig.boil(frame, 1)) }
  }

  private fun layer(canvas: Canvas, bitmap: Bitmap, cx: Float, cy: Float, size: Float, turn: Float, nudge: FloatArray, ink: Int?, alpha: Float, grown: Float) {
    val half = size * grown / 2f
    if (filters.size > 64) filters.clear()
    paint.colorFilter = ink?.let { filters.getOrPut(it) { PorterDuffColorFilter(it, PorterDuff.Mode.SRC_IN) } }
    paint.alpha = (alpha * 255f).toInt().coerceIn(0, 255)
    box.set(cx - half, cy - half, cx + half, cy + half)
    canvas.save()
    canvas.translate(nudge[0] * size / DRAWING, nudge[1] * size / DRAWING)
    canvas.rotate(turn + nudge[2], cx, cy)
    canvas.drawBitmap(bitmap, null, box, paint)
    canvas.restore()
  }

  @SuppressLint("DiscouragedApi")
  private fun bitmap(who: String, name: String, px: Int): Bitmap? {
    val key = "${who}_$name"
    cache.get(key)?.let { return it }
    val res = context.resources
    val id = res.getIdentifier("diablo_head_$key", "drawable", context.packageName)
    if (id == 0 || px <= 0) return null
    var now = BitmapFactory.decodeResource(res, id, BitmapFactory.Options().apply { inScaled = false }) ?: return null
    // Halved first when it shrinks by more than two, so the thin lines stay smooth.
    while (now.width / 2 >= px) now = Bitmap.createScaledBitmap(now, now.width / 2, now.height / 2, true)
    return Bitmap.createScaledBitmap(now, px, px, true).also { cache.put(key, it) }
  }

  private companion object {
    const val DRAWING = 512f
    /** The glow's canvas is 44 px wider than the drawings on every side. */
    const val GLOW = 600f / 512f
    /** Room for both heads, a few faces and every take of the talking mouths on a dense screen. */
    const val CACHE_BYTES = 48 * 1024 * 1024
    val STILL = floatArrayOf(0f, 0f, 0f)
  }
}

/** The head of whoever is on, one for every orb on the phone, so they all wear the same face. Main thread only. */
internal object Heads {
  private val tables = HashMap<String, HeadTable?>()
  private val rigs = HashMap<String, HeadRig>()

  /** The head that is on, or null when the app came without its drawings: then the orb is the brush face. */
  fun of(context: Context): HeadRig? = table(context)?.let { table -> rigs.getOrPut(table.who) { HeadRig(table) } }

  /** How wide the orb is, in its own units. */
  fun reach(context: Context): Float = table(context)?.reach ?: OrbLook.DISC_AWAKE

  private fun table(context: Context): HeadTable? {
    val who = if (Talk.persona == "milim") "milim" else "diablo"
    return tables.getOrPut(who) {
      val faces = read(context, "diablo_head_${who}_faces")
      val moments = read(context, "diablo_head_${who}_moments")
      if (faces == null || moments == null) null else HeadTable.parse(who, faces, moments)
    }
  }

  @SuppressLint("DiscouragedApi")
  private fun read(context: Context, name: String): String? {
    val res = context.resources
    val id = res.getIdentifier(name, "raw", context.packageName)
    return if (id == 0) null else res.openRawResource(id).use { it.readBytes().toString(Charsets.UTF_8) }
  }
}

/**
 * The desktop orb, drawn the way presence/Orb.qml draws it: the drawn head of whoever is on (HeadArt).
 * Without its drawings it is the brush face: a glow in the colour of what he is doing, the dark disc, his face in that colour lightened, the horns over it in who is on, and a
 * ring around the disc with a thin gap where the horns cross it. Asleep he is the smaller, paler
 * disc with a hairline rim and his sleeping face, and no glow. `unit` is pixels per desk pixel.
 */
internal class OrbArt(context: Context) {
  private val art = FaceArt(context)
  private val heads = HeadArt(context)
  private val glow = Paint(Paint.ANTI_ALIAS_FLAG)
  private val disc = Paint(Paint.ANTI_ALIAS_FLAG)
  private val rim = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
  private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
  private val cut = Paint().apply { xfermode = PorterDuffXfermode(PorterDuff.Mode.DST_OUT) }
  private var glowHue = 0
  private var glowShader: RadialGradient? = null
  private val band = RectF()

  fun draw(canvas: Canvas, rig: FaceRig, motion: OrbMotion, mood: FaceMood, persona: String?, cx: Float, cy: Float, unit: Float, own: HeadRig? = null) {
    if (own != null) {
      heads.draw(canvas, own, rig.frame, rig.take, motion, cx, cy, unit)
      return
    }
    val hue = OrbLook.hue(mood)
    val awake = OrbLook.awake(mood)
    val assembled = rig.whole == null
    val horns = assembled && awake

    if (motion.glow > 0f) {
      if (glowShader == null || glowHue != hue) {
        glowHue = hue
        glowShader = RadialGradient(
          0f, 0f, 1f,
          intArrayOf(OrbLook.withAlpha(hue, 0.4f), OrbLook.withAlpha(hue, 0.22f), OrbLook.withAlpha(hue, 0f)),
          floatArrayOf(0f, 0.6f, 1f),
          Shader.TileMode.CLAMP,
        )
      }
      val radius = OrbLook.GLOW * unit * motion.pulse
      canvas.save()
      canvas.translate(cx, cy)
      canvas.scale(radius, radius)
      glow.shader = glowShader
      glow.alpha = (motion.glow * 255f).toInt()
      canvas.drawCircle(0f, 0f, 1f, glow)
      canvas.restore()
    }

    val d = motion.disc * unit
    disc.color = OrbLook.disc(mood)
    canvas.drawCircle(cx, cy, d / 2f, disc)
    if (!horns) {
      rim.color = OrbLook.withAlpha(hue, if (awake) 0.7f else 0.35f)
      rim.strokeWidth = OrbLook.BORDER * unit
      canvas.drawCircle(cx, cy, d / 2f - rim.strokeWidth / 2f, rim)
    }

    val size = d * OrbLook.FACE_SCALE
    art.draw(canvas, rig, cx, cy, size, OrbLook.ink(mood), motion.face)
    if (!horns) return
    art.horns(canvas, rig.frame, cx, cy, size, OrbLook.horns(persona), motion.face)

    val e = size / 2f + OrbLook.GAP * unit
    band.set(cx - e, cy - e, cx + e, cy + e)
    val layer = canvas.saveLayer(band, null)
    ring.color = motion.ring
    ring.strokeWidth = OrbLook.RING * unit
    canvas.drawCircle(cx, cy, d / 2f - ring.strokeWidth / 2f, ring)
    canvas.saveLayer(band, cut)
    for (i in 0 until 16) {
      val a = i * PI / 8.0
      art.horns(canvas, rig.frame, cx + (cos(a) * OrbLook.GAP * unit).toFloat(), cy + (sin(a) * OrbLook.GAP * unit).toFloat(), size, Color.BLACK)
    }
    canvas.restoreToCount(layer)
  }
}

/** What his face shows for a phase of the talk. */
internal fun Talk.Phase.mood(): FaceMood = when (this) {
  Talk.Phase.RESTING -> FaceMood.RESTING
  Talk.Phase.LISTENING -> FaceMood.LISTENING
  Talk.Phase.THINKING -> FaceMood.THINKING
  Talk.Phase.SPEAKING -> FaceMood.SPEAKING
  Talk.Phase.TROUBLE -> FaceMood.TROUBLE
}

/** His voice's loudness while he speaks, from the one player in Talk, or null when it has no measure. */
internal fun voiceFor(p: Talk.Phase): Float? =
  if (p == Talk.Phase.SPEAKING && Talk.voiceMeasured()) Talk.voiceLevel() else null

/**
 * The desktop orb on its own, for the floating session and its typing bar. With `bobs` he rises
 * and falls the way the bubble does; asleep for 30 seconds he holds still.
 */
@SuppressLint("ViewConstructor")
internal class OrbView(context: Context, private val disc: Float, private val bobs: Boolean = true) : View(context) {
  private val rig = FaceRig()
  private val motion = OrbMotion()
  private val art = OrbArt(context)
  private val density = resources.displayMetrics.density
  private val born = SystemClock.uptimeMillis()
  private var stirred = born
  private val clock = BobClock()

  var phase = Talk.Phase.RESTING
    set(value) {
      if (field != value) stirred = SystemClock.uptimeMillis()
      field = value
      invalidate()
    }

  override fun onDraw(canvas: Canvas) {
    val now = SystemClock.uptimeMillis()
    val mood = phase.mood()
    val own = Heads.of(context)
    val level = voiceFor(phase)
    val next = rig.step(now, mood, level).let { mine -> own?.let { minOf(mine, it.step(now, Talk.signal(), rig, level)) } ?: mine }
    val moving = motion.step(now, mood, OrbLook.awake(mood) || own?.lingering == true)
    val still = !OrbLook.awake(mood) && !moving && now - stirred >= STILL_MS
    val live = (now - born) / 1000f
    val unit = disc * density / OrbLook.DISC_AWAKE
    val bob = if (bobs) OrbLook.bob(clock.at(live, still)) * density else 0f
    art.draw(canvas, rig, motion, mood, Talk.persona, width / 2f, height / 2f + bob, unit, own)
    if (!isShown) return
    if (!still && (bobs || moving)) postInvalidateOnAnimation() else postInvalidateDelayed(next - now)
  }

  private companion object {
    const val STILL_MS = 30_000L
  }
}
