package com.marcusrosado.diablo.ink

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.Rect
import android.graphics.RectF
import android.os.SystemClock
import android.view.ViewGroup
import android.view.ViewTreeObserver
import android.widget.HorizontalScrollView
import android.widget.TextView
import expo.modules.kotlin.AppContext
import expo.modules.kotlin.views.ExpoView
import kotlin.math.max
import kotlin.math.min

class InkView(context: Context, appContext: AppContext) : ExpoView(context, appContext), ViewTreeObserver.OnPreDrawListener {
  private class Part(val view: TextView, val text: CharSequence, val start: Int)

  private class Word(val start: Int, val end: Int, val at: Long)

  private class Mark(val box: RectF, val at: Long)

  var still = false
  var live = false
    set(on) {
      field = on
      if (on) inked = true
      watch()
    }

  private var inked = false
  private var watched: ViewTreeObserver? = null
  private var parts = listOf<Part>()
  private var whole = ""
  private var words = listOf<Word>()
  private var next = 0L
  private val erase = Paint().apply { xfermode = PorterDuffXfermode(PorterDuff.Mode.DST_OUT) }
  private val spill = 24 * resources.displayMetrics.density

  override fun onAttachedToWindow() {
    super.onAttachedToWindow()
    watch()
  }

  override fun onDetachedFromWindow() {
    watched?.takeIf { it.isAlive }?.removeOnPreDrawListener(this)
    watched = null
    words = listOf()
    super.onDetachedFromWindow()
  }

  private fun watch() {
    if (!inked || watched != null || !isAttachedToWindow) return
    watched = viewTreeObserver.also { it.addOnPreDrawListener(this) }
  }

  override fun onPreDraw(): Boolean {
    val views = ArrayList<TextView>()
    find(this, views)
    if (views.size != parts.size || views.indices.any { views[it] !== parts[it].view || views[it].text !== parts[it].text }) read(views)
    return true
  }

  private fun find(group: ViewGroup, into: ArrayList<TextView>) {
    for (i in 0 until group.childCount) {
      when (val child = group.getChildAt(i)) {
        is TextView -> into.add(child)
        is HorizontalScrollView -> Unit
        is ViewGroup -> find(child, into)
      }
    }
  }

  private fun read(views: List<TextView>) {
    val text = StringBuilder()
    parts = views.map { view ->
      if (text.isNotEmpty()) text.append('\n')
      Part(view, view.text, text.length).also { text.append(view.text) }
    }
    val was = whole
    whole = text.toString()
    if (whole == was) return
    val now = SystemClock.uptimeMillis()
    val most = min(was.length, whole.length)
    var head = 0
    while (head < most && was[head] == whole[head]) head++
    var tail = 0
    while (tail < most - head && was[was.length - 1 - tail] == whole[whole.length - 1 - tail]) tail++
    val moved = whole.length - was.length
    val kept = words.filter { now < it.at + FADE_MS }.mapNotNull {
      when {
        it.end <= head -> it
        it.start >= was.length - tail -> Word(it.start + moved, it.end + moved, it.at)
        else -> null
      }
    }
    words = if (still) listOf() else kept + fresh(head, whole.length - tail, now)
    if (words.isNotEmpty()) invalidate()
  }

  private fun fresh(from: Int, to: Int, now: Long): List<Word> {
    val spans = ArrayList<IntRange>()
    var at = from
    while (at < to) {
      while (at < to && whole[at].isWhitespace()) at++
      val start = at
      while (at < to && !whole[at].isWhitespace()) at++
      if (at > start) spans.add(start until at)
    }
    if (spans.isEmpty()) return listOf()
    val first = min(max(now, next), now + LAG_MS / 2)
    val step = min(STEP_MS, (now + LAG_MS - first).toFloat() / spans.size)
    next = first + (step * spans.size).toLong()
    return spans.mapIndexed { i, span -> Word(span.first, span.last + 1, first + (step * i).toLong()) }
  }

  override fun dispatchDraw(canvas: Canvas) {
    val now = SystemClock.uptimeMillis()
    val marks = if (words.isEmpty()) listOf() else words.filter { now < it.at + FADE_MS }.also { words = it }.flatMap(::marks)
    if (marks.isEmpty()) {
      super.dispatchDraw(canvas)
      return
    }
    val top = marks.minOf { it.box.top }
    val under = canvas.save()
    canvas.clipRect(-spill, -spill, width + spill, top)
    super.dispatchDraw(canvas)
    canvas.restoreToCount(under)
    val layer = canvas.saveLayer(-spill, top, width + spill, height + spill, null)
    super.dispatchDraw(canvas)
    for (mark in marks) {
      val t = ((now - mark.at).toFloat() / FADE_MS).coerceIn(0f, 1f)
      erase.alpha = (255 * (1 - t) * (1 - t)).toInt()
      canvas.drawRect(mark.box, erase)
    }
    canvas.restoreToCount(layer)
    postInvalidateOnAnimation()
  }

  private fun marks(word: Word): List<Mark> {
    val part = parts.lastOrNull { it.start <= word.start } ?: return listOf()
    val view = part.view
    val layout = view.layout ?: return listOf()
    if (view.text !== part.text || view.parent == null) return listOf()
    val start = word.start - part.start
    val end = min(word.end - part.start, part.text.length)
    if (start >= end) return listOf()
    val origin = Rect(0, 0, 0, 0)
    offsetDescendantRectToMyCoords(view, origin)
    val x = origin.left + view.totalPaddingLeft
    val y = origin.top + view.totalPaddingTop
    val firstLine = layout.getLineForOffset(start)
    val lastLine = layout.getLineForOffset(end - 1)
    return (firstLine..lastLine).map { line ->
      val from = if (line == firstLine) layout.getPrimaryHorizontal(start) else layout.getLineLeft(line)
      val to = if (line == lastLine && end < layout.getLineVisibleEnd(line)) layout.getPrimaryHorizontal(end) else layout.getLineRight(line)
      Mark(RectF(x + min(from, to) - 1, (y + layout.getLineTop(line)).toFloat(), x + max(from, to) + 1, (y + layout.getLineBottom(line)).toFloat()), word.at)
    }
  }

  private companion object {
    const val FADE_MS = 260L
    const val LAG_MS = 160L
    const val STEP_MS = 40f
  }
}
