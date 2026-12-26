package com.marcusrosado.diablo.app.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.horizontalScroll
import androidx.compose.ui.layout.layout
import androidx.compose.ui.unit.offset
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape as Outline
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.activity.compose.PredictiveBackHandler
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun Say(text: String, style: TextStyle, modifier: Modifier = Modifier, lines: Int = Int.MAX_VALUE) {
    Text(text, modifier, style = style, maxLines = lines, overflow = if (lines == Int.MAX_VALUE) TextOverflow.Clip else TextOverflow.Ellipsis)
}

@Composable
fun Fit(text: String, style: TextStyle, modifier: Modifier = Modifier, least: Int = 14) {
    BasicText(text, modifier, style = style, maxLines = 1, autoSize = TextAutoSize.StepBased(least.sp, style.fontSize, 1.sp))
}

@Composable
fun rememberNow(everyMs: Long = 1_000, on: Boolean = true): Double {
    val now by produceState(System.currentTimeMillis() / 1000.0, everyMs, on) {
        while (true) {
            value = System.currentTimeMillis() / 1000.0
            if (!on) break
            delay(everyMs)
        }
    }
    return now
}

@Composable
fun reducedMotion(): Boolean {
    val context = LocalContext.current
    return remember { android.provider.Settings.Global.getFloat(context.contentResolver, android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
}

@Composable
fun IconButton(glyph: Glyph, label: String, modifier: Modifier = Modifier, tint: Color = Tint.text, fill: Color = Color.Transparent, size: Dp = 48.dp, icon: Dp = 22.dp, enabled: Boolean = true, onClick: () -> Unit) {
    Box(
        modifier.size(size).clip(CircleShape).background(fill).clickable(enabled = enabled, role = Role.Button, onClick = onClick).semantics { contentDescription = label },
        contentAlignment = Alignment.Center,
    ) { Icon(glyph, tint = tint, size = icon) }
}

@Composable
fun Chip(label: String, modifier: Modifier = Modifier, strong: Boolean = false, enabled: Boolean = true, glyph: Glyph? = null, fill: Color = Tint.press, onClick: () -> Unit) {
    val ink = if (strong) Tint.attention else Tint.text
    Row(
        modifier.heightIn(min = 40.dp).clip(Shape.control).background(if (strong) Tint.attention.copy(alpha = 0.2f) else fill).clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .graphicsLayer { alpha = if (enabled) 1f else 0.5f }.padding(horizontal = 16.dp, vertical = 9.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        glyph?.let { Icon(it, tint = ink, size = 18.dp) }
        Say(label, Type.sub.strong.ink(ink))
    }
}

@Composable
fun BigButton(label: String, modifier: Modifier = Modifier, enabled: Boolean = true, glyph: Glyph? = null, fill: Color = Tint.text, ink: Color = Tint.bg, onClick: () -> Unit) {
    Row(
        modifier.height(52.dp).clip(CircleShape).background(if (enabled) fill else Tint.press).clickable(enabled = enabled, role = Role.Button, onClick = onClick).padding(horizontal = 24.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.CenterHorizontally), verticalAlignment = Alignment.CenterVertically,
    ) {
        glyph?.let { Icon(it, tint = if (enabled) ink else Tint.dim) }
        Say(label, Type.row.strong.ink(if (enabled) ink else Tint.dim), lines = 1)
    }
}

fun Modifier.bleed(by: Dp): Modifier = layout { measurable, limits ->
    val out = by.roundToPx()
    val laid = measurable.measure(limits.offset(horizontal = out * 2))
    layout((laid.width - out * 2).coerceAtLeast(0), laid.height) { laid.place(-out, 0) }
}

@Composable
fun Modifier.touch(by: Dp = 10.dp, role: Role = Role.Button, onClick: () -> Unit): Modifier = bleed(by).clip(Shape.field).clickable(role = role, onClick = onClick).padding(horizontal = by)

@Composable
fun Shelf(modifier: Modifier = Modifier, state: androidx.compose.foundation.ScrollState = rememberScrollState(), by: Dp = 16.dp, gap: Dp = 10.dp, content: @Composable RowScope.() -> Unit) {
    Row(modifier.bleed(by).fillMaxWidth().horizontalScroll(state).padding(horizontal = by), horizontalArrangement = Arrangement.spacedBy(gap), content = content)
}

@Composable
fun Card(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, pad: Dp = 16.dp, gap: Dp = 12.dp, fill: Color = Tint.raised, shape: Outline = Shape.card, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier.clip(shape).background(fill).let { if (onClick != null) it.clickable(role = Role.Button, onClick = onClick) else it }.padding(pad),
        verticalArrangement = Arrangement.spacedBy(gap), content = content,
    )
}

@Composable
fun <T> Segments(options: List<Pair<T, String>>, chosen: T, modifier: Modifier = Modifier, fill: Color = Tint.raised, onChoose: (T) -> Unit) {
    Row(modifier.height(40.dp).clip(Shape.control).background(fill).padding(3.dp)) {
        for ((value, label) in options) {
            val on = value == chosen
            Box(
                Modifier.weight(1f).fillMaxSize().clip(Shape.field).background(if (on) Tint.press else Color.Transparent).clickable(role = Role.Tab) { onChoose(value) },
                contentAlignment = Alignment.Center,
            ) { Say(label, Type.sub.strong.ink(if (on) Tint.text else Tint.dim), lines = 1) }
        }
    }
}

@Composable
fun Bar(title: String?, onBack: (() -> Unit)?, modifier: Modifier = Modifier, back: Glyph = Glyph.BACK, backLabel: String = S.back, actions: @Composable RowScope.() -> Unit = {}) {
    val edges = LocalEdges.current
    Row(
        modifier.fillMaxWidth().padding(top = edges.top, start = edges.left + 4.dp, end = edges.right + 4.dp).height(56.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (onBack != null) IconButton(back, backLabel, onClick = onBack) else Spacer(Modifier.size(12.dp))
        if (title != null) Say(title, Type.title.copy(fontSize = 19.sp), Modifier.weight(1f).padding(horizontal = 6.dp), lines = 1) else Spacer(Modifier.weight(1f))
        actions()
    }
}

@Composable
fun WorkLine(color: Color?, modifier: Modifier = Modifier) {
    val still = reducedMotion()
    if (color == null) {
        Spacer(modifier.fillMaxWidth().height(2.dp))
        return
    }
    val at = if (still) 0.35f else rememberInfiniteTransition(label = "sweep").animateFloat(-0.35f, 1f, infiniteRepeatable(tween(1400, easing = LinearEasing), RepeatMode.Restart), label = "sweep").value
    Spacer(modifier.fillMaxWidth().height(2.dp).drawBehind { drawRect(color, Offset(size.width * at, 0f), Size(size.width * 0.35f, size.height)) })
}

@Composable
fun Dots(color: Color = Tint.sub, modifier: Modifier = Modifier) {
    val still = reducedMotion()
    val beat = rememberInfiniteTransition(label = "dots")
    Row(modifier, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        repeat(3) { i ->
            val up by beat.animateFloat(0f, 1f, infiniteRepeatable(tween(420, delayMillis = i * 140, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "dot")
            Box(Modifier.size(8.dp).graphicsLayer {
                val t = if (still) 0.5f else up
                alpha = 0.45f + t * 0.55f
                translationY = (2 - t * 4) * density
            }.background(color, CircleShape))
        }
    }
}

class SheetHost {
    var shown by mutableStateOf<Shown?>(null)
        private set

    class Shown(val content: @Composable ColumnScope.(close: () -> Unit) -> Unit)

    fun open(content: @Composable ColumnScope.(close: () -> Unit) -> Unit) {
        shown = Shown(content)
    }

    fun drop(which: Shown) {
        if (shown === which) shown = null
    }
}

val LocalSheet = compositionLocalOf { SheetHost() }

@Composable
fun BoxScope.Sheets(host: SheetHost) {
    val sheet = host.shown ?: return
    val edges = LocalEdges.current
    val scope = rememberCoroutineScope()
    val up = remember(sheet) { Animatable(0f) }
    var tall by remember(sheet) { mutableIntStateOf(1) }
    val close: () -> Unit = {
        scope.launch {
            up.animateTo(0f, tween(180))
            host.drop(sheet)
        }
    }
    LaunchedEffect(sheet) { up.animateTo(1f, tween(260, easing = FastOutSlowInEasing)) }
    PredictiveBackHandler { progress ->
        try {
            progress.collect { up.snapTo(1f - it.progress * 0.15f) }
            close()
        } catch (e: CancellationException) {
            scope.launch { up.animateTo(1f) }
            throw e
        }
    }
    Box(Modifier.matchParentSize().graphicsLayer { alpha = up.value }.background(Tint.scrim).clickable(remember { MutableInteractionSource() }, null, onClickLabel = S.close, onClick = close))
    val drag = rememberDraggableState { by -> scope.launch { up.snapTo((up.value - by / tall).coerceIn(0f, 1f)) } }
    Column(
        Modifier.align(Alignment.BottomCenter).padding(top = edges.top + 24.dp).widthIn(max = 640.dp).fillMaxWidth().aboveSheetKeys()
            .onSizeChanged { tall = it.height.coerceAtLeast(1) }.graphicsLayer { translationY = (1f - up.value) * tall }
            .clip(Shape.sheet).background(Tint.surface)
            .clickable(remember { MutableInteractionSource() }, null) {},
    ) {
        Box(
            Modifier.fillMaxWidth().height(28.dp).draggable(drag, Orientation.Vertical, onDragStopped = { speed -> if (up.value < 0.7f || speed > 1200f) close() else scope.launch { up.animateTo(1f) } }),
            contentAlignment = Alignment.Center,
        ) { Box(Modifier.size(36.dp, 4.dp).background(Tint.hisLine, CircleShape)) }
        Column(
            Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()).padding(start = 20.dp + edges.left, end = 20.dp + edges.right, bottom = 20.dp + edges.bottom),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) { sheet.content(this, close) }
    }
}

@Composable
private fun Modifier.aboveSheetKeys(): Modifier {
    val keys by rememberUpdatedState(LocalKeys.current)
    return layoutAbove { keys() }
}
