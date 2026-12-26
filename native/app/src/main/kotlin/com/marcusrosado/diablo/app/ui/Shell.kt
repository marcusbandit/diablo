package com.marcusrosado.diablo.app.ui

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateIntAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntRect
import androidx.compose.ui.unit.constrainHeight
import androidx.compose.ui.unit.offset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.semantics.clearAndSetSemantics
import kotlin.math.max

val WIDE = 600.dp

data class Edges(val left: Dp = 0.dp, val top: Dp = 0.dp, val right: Dp = 0.dp, val bottom: Dp = 0.dp)

val LocalEdges = compositionLocalOf { Edges() }
val LocalKeys = staticCompositionLocalOf { { 0 } }

@Composable
fun Modifier.aboveKeys(): Modifier {
    val keys = LocalKeys.current
    val rest = LocalEdges.current.bottom
    return layout { measurable, constraints ->
        val pad = max(keys(), rest.roundToPx())
        val placed = measurable.measure(constraints.offset(vertical = -pad))
        layout(placed.width, constraints.constrainHeight(placed.height + pad)) { placed.place(0, 0) }
    }
}

data class Halves(val page: IntRect, val talk: IntRect)

fun halves(width: Int, height: Int, wide: Boolean, fold: Fold, typingInTalk: Boolean): Halves {
    val whole = IntRect(0, 0, width, height)
    if (fold.seam == Seam.LEVEL && fold.bent && fold.start in 1 until height) {
        val top = IntRect(0, 0, width, fold.start)
        val bottom = IntRect(0, fold.end, width, height)
        return if (typingInTalk) Halves(bottom, top) else Halves(top, bottom)
    }
    if (!wide) return Halves(whole, whole)
    val left = if (fold.seam == Seam.UPRIGHT && fold.start in 1 until width) fold.start else width / 2
    val right = if (fold.seam == Seam.UPRIGHT && fold.start in 1 until width) fold.end else width / 2
    return Halves(IntRect(0, 0, left, height), IntRect(right, 0, width, height))
}

@Composable
private fun glide(to: IntRect): IntRect {
    val how = tween<Int>(300, easing = FastOutSlowInEasing)
    val l by animateIntAsState(to.left, how, label = "left")
    val t by animateIntAsState(to.top, how, label = "top")
    val r by animateIntAsState(to.right, how, label = "right")
    val b by animateIntAsState(to.bottom, how, label = "bottom")
    return IntRect(l, t, r, b)
}

@Composable
fun Shell(modifier: Modifier = Modifier, typingInTalk: Boolean = false, covered: Boolean = false, talk: @Composable (split: Boolean) -> Unit, page: @Composable (split: Boolean) -> Unit) {
    val fold = LocalFold.current
    val density = LocalDensity.current
    val insets = WindowInsets.bars
    val ime = WindowInsets.ime
    val keyboard = WindowInsets.isImeVisible
    BoxWithConstraints(modifier.fillMaxSize()) {
        val width = constraints.maxWidth
        val height = constraints.maxHeight
        val split = maxWidth >= WIDE || (fold.seam == Seam.LEVEL && fold.bent)
        val halves = halves(width, height, maxWidth >= WIDE, fold, typingInTalk && keyboard)
        val pageAt = glide(halves.page)
        val talkAt = glide(halves.talk)
        fun edges(of: IntRect): Edges = with(density) {
            Edges(
                max(0, insets.left - of.left).toDp(), max(0, insets.top - of.top).toDp(),
                max(0, of.right - (width - insets.right)).toDp(), max(0, of.bottom - (height - insets.bottom)).toDp(),
            )
        }
        val under by rememberUpdatedState(halves)
        val talkKeys = remember(density, height) { { max(0, under.talk.bottom - (height - ime.getBottom(density))) } }
        val pageKeys = remember(density, height) { { max(0, under.page.bottom - (height - ime.getBottom(density))) } }
        Layout(content = {
            Box(Modifier.clipToBounds().then(if (covered && !split) Modifier.clearAndSetSemantics {} else Modifier)) { CompositionLocalProvider(LocalEdges provides edges(halves.talk), LocalKeys provides talkKeys) { talk(split) } }
            Box(Modifier.clipToBounds()) { CompositionLocalProvider(LocalEdges provides edges(halves.page), LocalKeys provides pageKeys) { page(split) } }
        }) { slots, _ ->
            val placed = slots.zip(listOf(talkAt, pageAt)).map { (slot, at) -> slot.measure(Constraints.fixed(at.width.coerceAtLeast(0), at.height.coerceAtLeast(0))) to at }
            layout(width, height) { placed.forEach { (slot, at) -> slot.place(at.left, at.top) } }
        }
    }
}

@Composable
fun Twin(modifier: Modifier = Modifier, share: Float = 0.6f, first: @Composable () -> Unit, second: @Composable () -> Unit) {
    val fold = LocalFold.current
    val density = LocalDensity.current
    val insets = WindowInsets.bars
    val ime = WindowInsets.ime
    BoxWithConstraints(modifier.fillMaxSize()) {
        val width = constraints.maxWidth
        val height = constraints.maxHeight
        val split = maxWidth >= WIDE || (fold.seam == Seam.LEVEL && fold.bent)
        val halves = if (split) halves(width, height, maxWidth >= WIDE, fold, false) else (height * share).toInt().let { Halves(IntRect(0, 0, width, it), IntRect(0, it, width, height)) }
        val a = glide(halves.page)
        val b = glide(halves.talk)
        fun edges(of: IntRect): Edges = with(density) {
            Edges(max(0, insets.left - of.left).toDp(), max(0, insets.top - of.top).toDp(), max(0, of.right - (width - insets.right)).toDp(), max(0, of.bottom - (height - insets.bottom)).toDp())
        }
        val under by rememberUpdatedState(halves)
        val keys = remember(density, height) { { max(0, under.talk.bottom - (height - ime.getBottom(density))) } }
        Layout(content = {
            Box(Modifier.clipToBounds()) { CompositionLocalProvider(LocalEdges provides edges(halves.page)) { first() } }
            Box { CompositionLocalProvider(LocalEdges provides edges(halves.talk), LocalKeys provides keys) { second() } }
        }) { slots, _ ->
            val placed = slots.zip(listOf(a, b)).map { (slot, at) -> slot.measure(Constraints.fixed(at.width.coerceAtLeast(0), at.height.coerceAtLeast(0))) to at }
            layout(width, height) { placed.forEach { (slot, at) -> slot.place(at.left, at.top) } }
        }
    }
}

fun Modifier.layoutAbove(keys: () -> Int): Modifier = layout { measurable, constraints ->
    val pad = keys()
    val placed = measurable.measure(constraints.offset(vertical = -pad))
    layout(placed.width, constraints.constrainHeight(placed.height + pad)) { placed.place(0, 0) }
}
