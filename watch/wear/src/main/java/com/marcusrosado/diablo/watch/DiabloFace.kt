package com.marcusrosado.diablo.watch

import android.graphics.Paint
import android.graphics.Rect
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameMillis
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.watch.FaceRig.Mood
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt
import kotlin.random.Random

private val OUT_CUBIC = CubicBezierEasing(0.33f, 1f, 0.68f, 1f)

/** The colour of what he is doing, the same as the phone's floating face. */
fun hueOf(mood: Mood): Color = when (mood) {
    Mood.Asleep, Mood.Resting -> Color(0xFF8D96A0)
    Mood.Listening -> Ink.listening
    Mood.Thinking -> Ink.attention
    Mood.Talking, Mood.Delighted -> Ink.speaking
    Mood.Sorry -> Ink.trouble
}

private var shared: FaceArt? = null

@Composable
private fun rememberFaceArt(): FaceArt {
    val context = LocalContext.current.applicationContext
    return remember { shared ?: FaceArt(context).also { shared = it } }
}

/**
 * His face, drawn from the horns, his eyes and his mouth the way the desktop orb draws it: the
 * horns boil through four frames, he blinks and glances, the resting mouth follows a sideways
 * glance, and while he speaks the mouth moves with his voice. Still, it draws once and holds:
 * nothing runs while he sleeps or the watch is dimmed.
 */
@Composable
fun DiabloFace(mood: Mood, voice: () -> Float, still: Boolean, modifier: Modifier = Modifier, ink: Color? = null) {
    val art = rememberFaceArt()
    val level by rememberUpdatedState(voice)
    var frame by remember { mutableIntStateOf(1) }
    var blinking by remember { mutableStateOf(false) }
    var glance by remember { mutableStateOf<String?>(null) }
    var mouth by remember { mutableStateOf("rest") }
    var take by remember { mutableIntStateOf(1) }
    val shift = remember { Animatable(0f) }
    var px by remember { mutableIntStateOf(0) }
    val tint by animateColorAsState(ink ?: lerp(Ink.text, hueOf(mood), 0.22f), tween(300), label = "ink")

    LaunchedEffect(mood, px) {
        if (px > 0) withContext(Dispatchers.Default) {
            art.warm(FaceRig.whole(mood)?.let { listOf(it) } ?: (listOf("horns") + FaceRig.layersFor(mood)), px)
        }
    }

    LaunchedEffect(mood, still) {
        glance = null
        blinking = false
        mouth = FaceRig.act(mood)?.mouth ?: "rest"
        shift.snapTo(0f)
        if (still) return@LaunchedEffect
        launch {
            val gap = if (FaceRig.whole(mood) != null) FaceRig.BOIL_ASLEEP_MS else FaceRig.BOIL_AWAKE_MS
            while (isActive) {
                delay(gap)
                frame = FaceRig.nextFrame(frame)
            }
        }
        if (FaceRig.act(mood) == null) return@LaunchedEffect
        launch {
            while (isActive) {
                delay(FaceRig.blinkGap())
                blinking = true
                delay(FaceRig.BLINK_MS)
                blinking = false
            }
        }
        if (mood == Mood.Talking) {
            launch {
                while (isActive) {
                    delay(95L + Random.nextLong(50L))
                    val next = FaceRig.mouthFor(level(), mouth)
                    if (next != mouth) {
                        take = FaceRig.nextTake(take)
                        mouth = next
                    }
                }
            }
        } else {
            launch {
                while (isActive) {
                    delay(FaceRig.glanceGap())
                    val g = FaceRig.glance(mood) ?: continue
                    glance = g
                    shift.animateTo(FaceRig.mouthShift(g), tween(FaceRig.GLIDE_MS, easing = OUT_CUBIC))
                    delay(FaceRig.glanceHold())
                    glance = null
                    shift.animateTo(0f, tween(FaceRig.GLIDE_MS, easing = OUT_CUBIC))
                }
            }
        }
    }

    val paint = remember { Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG) }
    val box = remember { Rect() }
    Canvas(modifier) {
        val side = minOf(size.width, size.height).roundToInt()
        if (side != px) px = side
        val left = ((size.width - side) / 2f).roundToInt()
        val top = ((size.height - side) / 2f).roundToInt()
        paint.color = tint.toArgb()
        val whole = FaceRig.whole(mood)
        val layers = if (whole != null) {
            listOf("$whole/$frame" to 0f)
        } else {
            val eyes = FaceRig.eyes(mood, glance, blinking)
            val wide = side * 512f / FaceArt.CROP.width()
            listOf("horns/$frame" to 0f, "eyes/$eyes/$frame" to 0f, "mouths/$mouth/$take" to shift.value * wide)
        }
        drawIntoCanvas { canvas ->
            for ((path, dx) in layers) {
                val bmp = art.get(path, side) ?: continue
                val x = left + dx.roundToInt()
                box.set(x, top, x + side, top + side)
                canvas.nativeCanvas.drawBitmap(bmp, null, box, paint)
            }
        }
    }
}

/**
 * The ring round the edge of the screen, in the colour of what he is doing: it swells with
 * Marcus's voice while he listens and with Diablo's while he speaks, and an arc runs round it
 * while he thinks. It only redraws while something moves.
 */
@Composable
fun EdgeRing(mood: Mood, level: () -> Float, still: Boolean, modifier: Modifier = Modifier) {
    val shown = !still && mood != Mood.Asleep && mood != Mood.Resting
    val hue by animateColorAsState(if (shown) hueOf(mood) else Color.Transparent, tween(300), label = "ring")
    var spin by remember { mutableFloatStateOf(0f) }
    var swell by remember { mutableFloatStateOf(0f) }
    val read by rememberUpdatedState(level)
    LaunchedEffect(mood, still) {
        swell = 0f
        if (still) return@LaunchedEffect
        val moving = mood == Mood.Thinking || mood == Mood.Listening || mood == Mood.Talking
        if (!moving) return@LaunchedEffect
        val start = withFrameMillis { it }
        while (isActive) {
            withFrameMillis { now ->
                if (mood == Mood.Thinking) spin = ((now - start) * 0.33f) % 360f
                val heard = if (mood == Mood.Thinking) 0f else read()
                swell += (heard - swell) * if (heard > swell) 0.45f else 0.12f
            }
        }
    }
    Canvas(modifier) {
        if (hue.alpha <= 0.01f) return@Canvas
        val r = size.minDimension / 2f
        val center = Offset(size.width / 2f, size.height / 2f)
        val base = 3.dp.toPx()
        val width = base + swell * 7.dp.toPx()
        drawCircle(
            brush = Brush.radialGradient(
                0f to Color.Transparent,
                ((r - width * 3f) / r).coerceIn(0f, 1f) to Color.Transparent,
                1f to hue.copy(alpha = hue.alpha * (0.22f + 0.4f * swell)),
                center = center,
                radius = r,
            ),
            radius = r,
            center = center,
        )
        val inset = width / 2f + 1.dp.toPx()
        drawCircle(hue.copy(alpha = hue.alpha * 0.85f), radius = r - inset, center = center, style = Stroke(width))
        if (mood == Mood.Thinking) {
            drawArc(
                color = Color(0xFFFFD6B8),
                startAngle = spin,
                sweepAngle = 80f,
                useCenter = false,
                topLeft = Offset(center.x - r + inset, center.y - r + inset),
                size = Size((r - inset) * 2f, (r - inset) * 2f),
                style = Stroke(width + 1.dp.toPx(), cap = StrokeCap.Round),
            )
        }
    }
}
