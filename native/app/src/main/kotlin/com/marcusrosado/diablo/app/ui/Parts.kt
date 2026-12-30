package com.marcusrosado.diablo.app.ui

import androidx.compose.foundation.background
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
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

@Composable
fun Spot(color: Color, size: Dp = 10.dp, modifier: Modifier = Modifier) = Box(modifier.size(size).background(color, CircleShape))

@Composable
fun Tag(text: String, ink: Color, modifier: Modifier = Modifier) {
    Say(text, Type.small.strong.ink(ink), modifier.clip(CircleShape).background(ink.copy(alpha = 0.16f)).padding(horizontal = 10.dp, vertical = 4.dp), lines = 1)
}

@Composable
fun Swatch(label: String, ink: Color, on: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    FilterChip(on, onClick, { Text(label) }, modifier, leadingIcon = { Spot(ink) })
}

@Composable
fun Flow(modifier: Modifier = Modifier, gap: Dp = 8.dp, across: Dp = gap, content: @Composable FlowRowScope.() -> Unit) = FlowRow(modifier, horizontalArrangement = Arrangement.spacedBy(across), verticalArrangement = Arrangement.spacedBy(gap), content = content)

@Composable
fun Meter(part: Float, color: Color, modifier: Modifier = Modifier, tall: Dp = 8.dp) {
    val at = eased(part.coerceIn(0f, 1f))
    LinearProgressIndicator({ at }, modifier.fillMaxWidth().height(tall), color, Tint.press, gapSize = if (part <= 0f) 0.dp else 3.dp, drawStopIndicator = {})
}

@Composable
fun Figure(value: String, unit: String, modifier: Modifier = Modifier, size: Int = 52, ink: Color = Tint.text, trailing: @Composable RowScope.() -> Unit = {}) {
    Row(modifier, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
        Fit(value, Type.number(size).ink(ink), Modifier.weight(1f, fill = false).alignByBaseline())
        if (unit.isNotEmpty()) Say(unit, Type.sub.strong.quiet, Modifier.alignByBaseline())
        trailing()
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
    Card(modifier.fillMaxWidth(), onClick = onClick, pad = 0.dp, fill = Tint.attention.copy(alpha = 0.14f), shape = Shape.control) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Say(text, Type.sub.strong, Modifier.weight(1f))
            Say(action, Type.sub.strong.ink(Tint.attention))
        }
    }
}

@Composable
fun ColumnScope.Confirm(question: String, yes: String, close: () -> Unit, busy: Boolean = false, fault: String? = null, onYes: () -> Unit) {
    Say(question, Type.title)
    fault?.let { Say(it, Type.sub.strong.ink(Tint.attention)) }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        BigButton(S.cancel, Modifier.weight(1f), quiet = true, onClick = close)
        BigButton(yes, Modifier.weight(1f), enabled = !busy, fill = Tint.scheme.error, ink = Tint.scheme.onError, onClick = onYes)
    }
}
