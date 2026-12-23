package com.marcusrosado.diablo.assist

import android.animation.ValueAnimator
import android.text.Spannable
import android.text.SpannableStringBuilder
import android.text.TextPaint
import android.text.style.CharacterStyle
import android.view.View
import android.view.animation.DecelerateInterpolator
import android.widget.ScrollView
import android.widget.TextView

internal class Growing(private val text: TextView, private val scroll: ScrollView) {
  private class Fresh : CharacterStyle() {
    var shown = 0f

    override fun updateDrawState(paint: TextPaint) {
      paint.alpha = (paint.alpha * shown).toInt()
    }
  }

  private var said = ""
  private var fade: ValueAnimator? = null

  fun plain(line: String) {
    stop()
    said = ""
    if (text.text.toString() != line) text.text = line
  }

  fun reply(line: String) {
    if (line == said) return
    val was = if (said.isEmpty()) "" else text.text.toString()
    said = line
    stop()
    val next = SpannableStringBuilder(Talk.readable(line))
    val same = was.commonPrefixWith(next).length
    val grows = was.isNotEmpty() && same >= was.length / 2
    val follows = grows && !scroll.canScrollVertically(1)
    val tall = text.height
    if (grows && next.length > same) fadeIn(next, same) else text.text = next
    after { more ->
      if (!grows) scroll.scrollTo(0, 0)
      else if (follows && more - tall <= scroll.height / 2) scroll.smoothScrollTo(0, more)
    }
  }

  private fun fadeIn(next: SpannableStringBuilder, from: Int) {
    val fresh = Fresh()
    next.setSpan(fresh, from, next.length, Spannable.SPAN_EXCLUSIVE_EXCLUSIVE)
    text.text = next
    fade = ValueAnimator.ofFloat(0f, 1f).apply {
      duration = FADE_MS
      interpolator = DecelerateInterpolator()
      addUpdateListener {
        fresh.shown = it.animatedValue as Float
        text.invalidate()
      }
      start()
    }
  }

  private fun stop() {
    fade?.end()
    fade = null
  }

  private fun after(done: (Int) -> Unit) {
    text.addOnLayoutChangeListener(object : View.OnLayoutChangeListener {
      override fun onLayoutChange(v: View, l: Int, t: Int, r: Int, b: Int, ol: Int, ot: Int, or: Int, ob: Int) {
        v.removeOnLayoutChangeListener(this)
        scroll.post { done(v.height) }
      }
    })
    text.requestLayout()
  }

  private companion object {
    const val FADE_MS = 260L
  }
}
