package com.marcusrosado.diablo.assist

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.PorterDuff
import android.graphics.PorterDuffColorFilter
import android.graphics.drawable.Drawable
import android.os.SystemClock
import android.view.View
import androidx.core.content.res.ResourcesCompat
import com.marcusrosado.diablo.face.FaceMood
import com.marcusrosado.diablo.face.FaceRig
import kotlin.math.min

/** The drawings for a FaceRig, tinted in one ink. */
internal class FaceArt(private val context: Context, ink: Int) {
  private val filter = PorterDuffColorFilter(ink, PorterDuff.Mode.SRC_IN)
  private val cache = HashMap<String, Drawable?>()

  fun draw(canvas: Canvas, rig: FaceRig, cx: Float, cy: Float, size: Float) {
    val half = size / 2f
    val l = (cx - half).toInt()
    val t = (cy - half).toInt()
    val r = (cx + half).toInt()
    val b = (cy + half).toInt()
    drawable("diablo_horns", rig.frame)?.let {
      it.setBounds(l, t, r, b)
      it.draw(canvas)
    }
    drawable("diablo_eyes_${rig.eyes}", rig.frame)?.let {
      it.setBounds(l, t, r, b)
      it.draw(canvas)
    }
    drawable("diablo_mouth_${rig.mouth}", rig.take)?.let {
      val dx = (rig.shift * size).toInt()
      it.setBounds(l + dx, t, r + dx, b)
      it.draw(canvas)
    }
  }

  @SuppressLint("DiscouragedApi")
  private fun drawable(name: String, n: Int): Drawable? {
    val key = "${name}_$n"
    if (cache.containsKey(key)) return cache[key]
    val res = context.resources
    val id = res.getIdentifier("${name}_$n", "drawable", context.packageName)
      .takeIf { it != 0 } ?: res.getIdentifier("${name}_1", "drawable", context.packageName)
    val d = if (id == 0) null else ResourcesCompat.getDrawable(res, id, null)?.mutate()?.apply { colorFilter = filter }
    cache[key] = d
    return d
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

/** A FaceRig drawn on its own, for the floating session's orb and typing bar. */
@SuppressLint("ViewConstructor")
internal class FaceView(context: Context, ink: Int) : View(context) {
  private val rig = FaceRig()
  private val art = FaceArt(context, ink)

  var phase = Talk.Phase.RESTING
    set(value) {
      field = value
      invalidate()
    }

  override fun onDraw(canvas: Canvas) {
    val now = SystemClock.uptimeMillis()
    val next = rig.step(now, phase.mood(), voiceFor(phase))
    art.draw(canvas, rig, width / 2f, height / 2f, min(width, height).toFloat())
    if (isShown) postInvalidateDelayed(next - now)
  }
}
