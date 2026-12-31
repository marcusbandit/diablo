package com.marcusrosado.diablo.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

@Composable
fun Spot(color: Color, size: Dp = 10.dp, modifier: Modifier = Modifier) = Box(modifier.size(size).background(color, CircleShape))

@Composable
fun Tag(text: String, ink: Color, modifier: Modifier = Modifier) {
    Say(text, Type.small.strong.ink(ink), modifier.clip(CircleShape).background(ink.wash).padding(horizontal = 10.dp, vertical = 4.dp), lines = 1)
}

@Composable
fun Swatch(label: String, ink: Color, on: Boolean, modifier: Modifier = Modifier, enabled: Boolean = true, glyph: Glyph? = null, onClick: () -> Unit) {
    FilterChip(on, onClick, { Text(label) }, modifier, enabled, leadingIcon = { if (glyph == null) Spot(ink) else Icon(glyph, tint = ink, size = FilterChipDefaults.IconSize) })
}

@Composable
fun Option(on: Boolean, ink: Color, modifier: Modifier = Modifier, idle: Color = Tint.press, enabled: Boolean = true, onClick: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    Surface(on, onClick, modifier.semantics { role = Role.Tab }, enabled, Shape.control, if (on) ink.copy(alpha = 0.26f) else idle, Tint.text) {
        Column(Modifier.padding(vertical = 9.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp), content = content)
    }
}

@Composable
fun Fault(text: String?, modifier: Modifier = Modifier) {
    if (!text.isNullOrEmpty()) Say(text, Type.sub.strong.ink(Tint.attention), modifier)
}

@Composable
fun Busy(words: String, modifier: Modifier = Modifier, trailing: @Composable RowScope.() -> Unit = {}) {
    Row(modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(Modifier.weight(1f).semantics(mergeDescendants = true) { contentDescription = words }, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Dots()
            Say(words, Type.sub.strong.quiet.tabular, lines = 1)
        }
        trailing()
    }
}

@Composable
fun Paper(name: String, sub: String, modifier: Modifier = Modifier) {
    Row(modifier, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Icon(Glyph.FILE, tint = Tint.sub, size = 20.dp)
        Column(Modifier.weight(1f, fill = false)) {
            Say(name, Type.sub.strong, lines = 1)
            Say(sub, Type.small.quiet, lines = 1)
        }
    }
}

fun Modifier.bar(ink: Color): Modifier = clip(Shape.tick).background(ink)

@Composable
fun Beads(inks: List<Color>, modifier: Modifier = Modifier, now: Int = -1) {
    Row(modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        inks.forEachIndexed { i, ink -> Box(Modifier.weight(1f).height(10.dp).let { if (i == now) it.border(2.dp, ink, CircleShape) else it.background(ink, CircleShape) }) }
    }
}

@Composable
fun Measured(label: String, value: String, modifier: Modifier = Modifier, ink: Color = Tint.text, lines: Int = 1, lead: (@Composable () -> Unit)? = null, bar: (@Composable () -> Unit)? = null) {
    Column(modifier, verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            lead?.invoke()
            Say(label, Type.sub.ink(ink), Modifier.weight(1f), lines = lines)
            Say(value, Type.sub.strong.tabular.ink(ink))
        }
        bar?.invoke()
    }
}

@Composable
fun Flow(modifier: Modifier = Modifier, gap: Dp = 8.dp, across: Dp = gap, content: @Composable FlowRowScope.() -> Unit) = FlowRow(modifier, horizontalArrangement = Arrangement.spacedBy(across), verticalArrangement = Arrangement.spacedBy(gap), content = content)

@Composable
fun Meter(part: Float, color: Color, modifier: Modifier = Modifier, tall: Dp = 8.dp) {
    val at = eased(part.coerceIn(0f, 1f))
    LinearProgressIndicator({ at }, modifier.fillMaxWidth().height(tall), color, Tint.press, gapSize = if (part <= 0f) 0.dp else 3.dp, drawStopIndicator = {})
}

@Composable
fun Figure(value: String, unit: String, modifier: Modifier = Modifier, size: Int = 52, ink: Color = Tint.text, trailing: (@Composable RowScope.() -> Unit)? = null) {
    Row(modifier, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
        Row(Modifier.weight(1f, fill = trailing != null).alignByBaseline(), horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            Fit(value, Type.number(size).ink(ink), Modifier.weight(1f, fill = false).alignByBaseline())
            if (unit.isNotEmpty()) Say(unit, Type.sub.strong.quiet, Modifier.alignByBaseline())
        }
        trailing?.invoke(this)
    }
}

@Composable
fun Stepper(less: String, more: String, modifier: Modifier = Modifier, fill: Color = Tint.raised, label: String = "", onStep: (Int) -> Boolean, value: @Composable (Modifier) -> Unit) {
    val haptic = LocalHapticFeedback.current
    val go = { by: Int -> if (onStep(by)) haptic.performHapticFeedback(HapticFeedbackType.SegmentTick) }
    Column(modifier.clip(Shape.card).background(fill).padding(vertical = if (label.isEmpty()) 2.dp else 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        if (label.isNotEmpty()) Say(label, Type.small.strong.quiet)
        Row(Modifier.padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(Glyph.MINUS, less) { go(-1) }
            value(Modifier.weight(1f))
            IconButton(Glyph.PLUS, more) { go(1) }
        }
    }
}

@Composable
fun Banner(text: String, action: String, modifier: Modifier = Modifier, onClick: () -> Unit) {
    Card(modifier.fillMaxWidth(), onClick = onClick, pad = 0.dp, fill = Tint.attention.wash, shape = Shape.control) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Say(text, Type.sub.strong, Modifier.weight(1f))
            Say(action, Type.sub.strong.ink(Tint.attention))
        }
    }
}

@Composable
fun ColumnScope.Confirm(question: String, yes: String, close: () -> Unit, busy: Boolean = false, fault: String? = null, onYes: () -> Unit) {
    Say(question, Type.title)
    Fault(fault)
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        BigButton(S.cancel, Modifier.weight(1f), quiet = true, onClick = close)
        BigButton(yes, Modifier.weight(1f), enabled = !busy, fill = Tint.scheme.error, ink = Tint.scheme.onError, onClick = onYes)
    }
}
