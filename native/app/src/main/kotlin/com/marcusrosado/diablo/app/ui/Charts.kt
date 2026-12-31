package com.marcusrosado.diablo.app.ui

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ProgressIndicatorDefaults
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.core.room.plainNumber
import com.marcusrosado.diablo.core.room.scaleOf
import com.marcusrosado.diablo.core.room.thousands
import kotlin.math.roundToInt

@Composable
fun grown(key: Any? = Unit): Float {
    val still = reducedMotion()
    var on by remember(key) { mutableStateOf(still) }
    LaunchedEffect(key) { on = true }
    val at by animateFloatAsState(if (on) 1f else 0f, tween(if (still) 0 else 520, easing = FastOutSlowInEasing), label = "grown")
    return at
}

@Composable
fun eased(to: Float): Float {
    val at by animateFloatAsState(to, tween(360, easing = FastOutSlowInEasing), label = "eased")
    return at
}

fun DrawScope.words(m: TextMeasurer, text: String, style: TextStyle, x: Float, y: Float, across: Float = 0f, down: Float = 0f) {
    val laid = m.measure(text, style, softWrap = false, maxLines = 1)
    val left = (x - laid.size.width * across).coerceIn(0f, (size.width - laid.size.width).coerceAtLeast(0f))
    drawText(laid, topLeft = Offset(left, y - laid.size.height * down))
}

fun DrawScope.pill(color: Color, left: Float, top: Float, width: Float, height: Float, start: Float = 0f, end: Float = 0f, level: Boolean = false) {
    if (width <= 0f || height <= 0f) return
    val s = CornerRadius(minOf(start, width / 2, height / 2))
    val e = CornerRadius(minOf(end, width / 2, height / 2))
    val path = Path().apply {
        addRoundRect(
            if (level) RoundRect(left, top, left + width, top + height, topLeftCornerRadius = s, topRightCornerRadius = e, bottomRightCornerRadius = e, bottomLeftCornerRadius = s)
            else RoundRect(left, top, left + width, top + height, topLeftCornerRadius = e, topRightCornerRadius = e, bottomRightCornerRadius = s, bottomLeftCornerRadius = s),
        )
    }
    drawPath(path, color)
}

fun DrawScope.split(parts: List<Pair<Color, Float>>, wide: Float) {
    val round = 6.dp.toPx()
    val sum = parts.sumOf { it.second.toDouble() }.toFloat().coerceAtLeast(0.01f)
    var x = 0f
    parts.forEachIndexed { i, (color, v) ->
        val last = i == parts.lastIndex
        val w = wide * v / sum
        pill(color, x, 0f, w - if (last) 0f else 2.dp.toPx(), size.height, if (i == 0) round else 0f, if (last) round else 0f, level = true)
        x += w
    }
}

@Composable
fun Split(parts: List<Pair<Color, Float>>, modifier: Modifier = Modifier, part: Float = 1f, tall: Dp = 10.dp) {
    val to = eased(part.coerceIn(0f, 1f)) * grown()
    Spacer(modifier.fillMaxWidth().height(tall).drawBehind { split(parts, size.width * to) })
}

data class Key(val label: String, val color: Color, val value: String = "", val hollow: Boolean = false)

@Composable
fun Legend(keys: List<Key>, modifier: Modifier = Modifier) {
    Flow(modifier, gap = 6.dp, across = 16.dp) {
        for (k in keys) Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            Spot(k.color, 10.dp)
            if (k.label.isNotEmpty()) Say(k.label, Type.small.quiet)
            if (k.value.isNotEmpty()) Say(k.value, Type.small.strong.tabular)
        }
    }
}

class Stack(val label: String, val parts: List<Pair<Color, Float>>, val said: String, val line: Float? = null, val missing: Boolean = false, val faint: Boolean = false)

@Composable
fun Columns(
    columns: List<Stack>, modifier: Modifier = Modifier, height: Dp = 170.dp, chosen: Int? = null, lineColor: Color = Tint.text, thickest: Dp = 26.dp, every: Int = 1,
    gap: ((Stack, Float, Float) -> Color?)? = null, onPick: ((Int) -> Unit)? = null,
) {
    val m = rememberTextMeasurer()
    val scale = scaleOf(columns.maxOfOrNull { c -> maxOf(c.parts.sumOf { it.second.toDouble() }, (c.line ?: 0f).toDouble()) } ?: 0.0, whole = true)
    val grow = grown()
    val sides = 38.dp
    Canvas(
        modifier.fillMaxWidth().height(height).pointerInput(columns, onPick) {
            if (onPick != null) detectTapGestures { at ->
                val left = sides.toPx()
                val i = ((at.x - left) / ((size.width - left) / columns.size)).toInt()
                if (at.x >= left && i in columns.indices) onPick(i)
            }
        }.semantics { contentDescription = columns.joinToString(". ") { it.said } },
    ) {
        val left = sides.toPx()
        val floor = size.height - 24.dp.toPx()
        val roof = 8.dp.toPx()
        val tall = floor - roof
        fun y(v: Double) = floor - (v / scale.top * tall).toFloat()
        for (mark in listOf(0.0) + scale.marks) {
            drawLine(Tint.line, Offset(left, y(mark)), Offset(size.width, y(mark)), 1.dp.toPx())
            words(m, if (mark % 1.0 == 0.0) thousands(mark.roundToInt()) else plainNumber(mark), Type.small.dim.tabular, left - 8.dp.toPx(), y(mark), 1f, 0.5f)
        }
        val slot = (size.width - left) / columns.size
        val w = minOf(thickest.toPx(), slot * 0.62f)
        val air = 2.dp.toPx()
        columns.forEachIndexed { i, c ->
            val x = left + slot * i + (slot - w) / 2
            val on = chosen == i
            if (on) pill(Tint.press, left + slot * i + slot * 0.04f, roof - 6.dp.toPx(), slot * 0.92f, size.height - roof + 6.dp.toPx(), 12.dp.toPx(), 12.dp.toPx())
            val shown = c.parts.filter { it.second > 0f }
            val sum = shown.sumOf { it.second.toDouble() }
            var under = 0.0
            shown.forEachIndexed { k, (color, v) ->
                val low = y(under * grow)
                under += v
                val high = y(under * grow)
                val last = k == shown.lastIndex
                pill(if (c.faint) color.copy(alpha = 0.55f) else color, x, high, w, (low - high - if (k == 0) 0f else air).coerceAtLeast(1.5f), 0f, if (last) 5.dp.toPx() else 0f)
            }
            if (c.missing) drawCircle(Tint.hisLine, 3.dp.toPx(), Offset(x + w / 2, floor - 8.dp.toPx()))
            c.line?.let { v ->
                val at = y(v.toDouble() * grow)
                val top = y(sum * grow)
                gap?.invoke(c, sum.toFloat(), v)?.let { tint ->
                    if (sum > 0 && at < top - 4.dp.toPx()) drawRoundRect(tint, Offset(x + 1.dp.toPx(), at), Size(w - 2.dp.toPx(), top - at - 3.dp.toPx()), CornerRadius(4.dp.toPx()), Stroke(1.5.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx()))))
                }
                val wide = 5.dp.toPx()
                drawLine(Tint.bg.copy(alpha = 0.9f), Offset(x - wide, at), Offset(x + w + wide, at), 7.dp.toPx(), StrokeCap.Round)
                drawLine(lineColor, Offset(x - wide, at), Offset(x + w + wide, at), 3.dp.toPx(), StrokeCap.Round)
            }
            if (i % every == (columns.size - 1) % every) words(m, c.label, if (on) Type.small.strong else Type.small.dim, x + w / 2, size.height, 0.5f, 1f)
        }
    }
}

@Composable
fun Ring(part: Float, color: Color, modifier: Modifier = Modifier, size: Dp = 84.dp, thick: Dp = 9.dp, aim: Float? = null, rest: Color = color.copy(alpha = 0.2f), shares: Boolean = false, content: @Composable BoxScope.() -> Unit = {}) {
    val at = eased(part.coerceIn(0f, 1f)) * grown()
    Box(modifier.size(size), contentAlignment = Alignment.Center) {
        CircularProgressIndicator({ at }, Modifier.fillMaxSize(), color, thick, rest, if (shares) StrokeCap.Butt else ProgressIndicatorDefaults.CircularDeterminateStrokeCap, if (shares) 1.5.dp else minOf(4.dp, thick / 3))
        if (aim != null && aim < 1f) Canvas(Modifier.fillMaxSize()) {
            val t = thick.toPx()
            drawArc(Tint.text, -90f + 360f * aim - 1.5f, 3f, false, Offset(t / 2, t / 2), Size(this.size.width - t, this.size.height - t), style = Stroke(t + 4.dp.toPx()))
        }
        content()
    }
}

class Dot(val label: String, val value: Float, val said: String)

@Composable
fun Lines(dots: List<Dot>, color: Color, modifier: Modifier = Modifier, height: Dp = 170.dp, chosen: Int? = null, onPick: (Int) -> Unit = {}) {
    val m = rememberTextMeasurer()
    val grow = grown(dots.size)
    val high = dots.maxOfOrNull { it.value } ?: 0f
    val low = dots.minOfOrNull { it.value } ?: 0f
    val scale = scaleOf(high.toDouble() * 1.05)
    val base = if (low > scale.top * 0.5) (scale.marks.lastOrNull { it <= low * 0.92 } ?: 0.0) else 0.0
    val sides = 34.dp
    Canvas(
        modifier.fillMaxWidth().height(height).pointerInput(dots) {
            detectTapGestures { at ->
                val left = sides.toPx()
                val step = (size.width - left - 14.dp.toPx()) / (dots.size - 1).coerceAtLeast(1)
                onPick(((at.x - left) / step).roundToInt().coerceIn(0, dots.lastIndex.coerceAtLeast(0)))
            }
        }.semantics { contentDescription = dots.joinToString(". ") { it.said } },
    ) {
        if (dots.isEmpty()) return@Canvas
        val left = sides.toPx()
        val floor = size.height - 24.dp.toPx()
        val roof = 14.dp.toPx()
        fun y(v: Double) = floor - ((v - base) / (scale.top - base) * (floor - roof)).toFloat()
        for (mark in (listOf(0.0) + scale.marks).filter { it >= base }) {
            drawLine(Tint.line, Offset(left, y(mark)), Offset(size.width, y(mark)), 1.dp.toPx())
            words(m, if (mark % 1.0 == 0.0) thousands(mark.roundToInt()) else plainNumber(mark), Type.small.dim.tabular, left - 8.dp.toPx(), y(mark), 1f, 0.5f)
        }
        val span = size.width - left - 14.dp.toPx()
        val at = dots.mapIndexed { i, d -> Offset(if (dots.size == 1) left + span / 2 else left + span * i / (dots.size - 1), y(base + (d.value - base) * grow)) }
        val line = Path().apply {
            at.forEachIndexed { i, p ->
                if (i == 0) moveTo(p.x, p.y) else {
                    val q = at[i - 1]
                    val mid = (q.x + p.x) / 2
                    cubicTo(mid, q.y, mid, p.y, p.x, p.y)
                }
            }
        }
        if (at.size > 1) {
            val fill = Path().apply {
                addPath(line)
                lineTo(at.last().x, floor)
                lineTo(at.first().x, floor)
                close()
            }
            drawPath(fill, Brush.verticalGradient(listOf(color.copy(alpha = 0.28f), color.copy(alpha = 0f)), roof, floor))
            drawPath(line, color, style = Stroke(2.5.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
        val pick = chosen ?: dots.lastIndex
        at.forEachIndexed { i, p ->
            if (i == pick) {
                drawLine(Tint.hisLine, Offset(p.x, roof), Offset(p.x, floor), 1.5.dp.toPx())
                drawCircle(Tint.raised, 8.dp.toPx(), p)
                drawCircle(color, 6.dp.toPx(), p)
            } else if (dots.size <= 16) {
                drawCircle(Tint.raised, 5.dp.toPx(), p)
                drawCircle(color, 3.5.dp.toPx(), p)
            }
        }
        words(m, dots.first().label, Type.small.dim, at.first().x, size.height, 0.3f, 1f)
        if (dots.size > 1) words(m, dots.last().label, Type.small.dim, at.last().x, size.height, 0.8f, 1f)
    }
}
