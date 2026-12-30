package com.marcusrosado.diablo.app.ui

import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape as Outline
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.offset
import androidx.compose.ui.unit.sp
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
    return remember { Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
}

@Composable
fun IconButton(glyph: Glyph, label: String, modifier: Modifier = Modifier, tint: Color = Color.Unspecified, fill: Color = Color.Unspecified, enabled: Boolean = true, onClick: () -> Unit) {
    val named = modifier.semantics { contentDescription = label }
    if (fill == Color.Unspecified) IconButton(onClick, IconButtonDefaults.shapes(), named, enabled, IconButtonDefaults.iconButtonColors(contentColor = tint)) { Icon(glyph) }
    else FilledIconButton(onClick, IconButtonDefaults.shapes(), named, enabled, IconButtonDefaults.filledIconButtonColors(containerColor = fill, contentColor = tint)) { Icon(glyph) }
}

@Composable
private fun RowScope.Inside(label: String, glyph: Glyph?, lines: Int = Int.MAX_VALUE) {
    if (glyph != null) {
        Icon(glyph, size = ButtonDefaults.IconSize)
        Spacer(Modifier.width(ButtonDefaults.IconSpacing))
    }
    Text(label, textAlign = TextAlign.Center, maxLines = lines, overflow = TextOverflow.Ellipsis)
}

@Composable
fun Chip(label: String, modifier: Modifier = Modifier, strong: Boolean = false, enabled: Boolean = true, glyph: Glyph? = null, lines: Int = Int.MAX_VALUE, onClick: () -> Unit) {
    val colors = if (strong) ButtonDefaults.buttonColors(containerColor = Tint.attention, contentColor = Tint.attentionInk) else ButtonDefaults.filledTonalButtonColors()
    Button(onClick, ButtonDefaults.shapes(), modifier, enabled, colors) { Inside(label, glyph, lines) }
}

@Composable
fun Pick(label: String, on: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    FilterChip(on, onClick, { Text(label) }, modifier, leadingIcon = if (on) ({ Icon(Glyph.CHECK, size = FilterChipDefaults.IconSize) }) else null)
}

@Composable
fun BigButton(label: String, modifier: Modifier = Modifier, enabled: Boolean = true, glyph: Glyph? = null, quiet: Boolean = false, fill: Color = Color.Unspecified, ink: Color = Color.Unspecified, onClick: () -> Unit) {
    val tall = ButtonDefaults.MediumContainerHeight
    val colors = if (quiet) ButtonDefaults.filledTonalButtonColors() else ButtonDefaults.buttonColors(containerColor = fill, contentColor = ink)
    Button(onClick, ButtonDefaults.shapesFor(tall), modifier.heightIn(min = tall), enabled, colors, contentPadding = ButtonDefaults.contentPaddingFor(tall)) { Inside(label, glyph) }
}

fun Modifier.bleed(by: Dp): Modifier = layout { measurable, limits ->
    val out = by.roundToPx()
    val laid = measurable.measure(limits.offset(horizontal = out * 2))
    layout((laid.width - out * 2).coerceAtLeast(0), laid.height) { laid.place(-out, 0) }
}

@Composable
fun Modifier.touch(by: Dp = 10.dp, role: Role = Role.Button, onClick: () -> Unit): Modifier = bleed(by).clip(Shape.field).clickable(role = role, onClick = onClick).padding(horizontal = by)

@Composable
fun Shelf(modifier: Modifier = Modifier, state: ScrollState = rememberScrollState(), by: Dp = 16.dp, gap: Dp = 10.dp, content: @Composable RowScope.() -> Unit) {
    Row(modifier.bleed(by).fillMaxWidth().horizontalScroll(state).padding(horizontal = by), horizontalArrangement = Arrangement.spacedBy(gap), content = content)
}

@Composable
fun Card(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, pad: Dp = 16.dp, gap: Dp = 12.dp, fill: Color = Tint.raised, shape: Outline = Shape.card, border: BorderStroke? = null, content: @Composable ColumnScope.() -> Unit) {
    val colors = CardDefaults.cardColors(containerColor = fill, contentColor = Tint.text)
    val inside: @Composable ColumnScope.() -> Unit = { Column(Modifier.padding(pad), verticalArrangement = Arrangement.spacedBy(gap), content = content) }
    if (onClick != null) Card(onClick, modifier, shape = shape, colors = colors, border = border, content = inside) else Card(modifier, shape, colors, border = border, content = inside)
}

@Composable
fun <T> Segments(options: List<Pair<T, String>>, chosen: T, modifier: Modifier = Modifier, lead: (@Composable (T) -> Unit)? = null, onChoose: (T) -> Unit) {
    Row(modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(ButtonGroupDefaults.ConnectedSpaceBetween)) {
        options.forEachIndexed { i, (value, label) ->
            ToggleButton(
                value == chosen, { onChoose(value) }, Modifier.weight(1f).semantics { role = Role.RadioButton },
                shapes = when (i) {
                    0 -> ButtonGroupDefaults.connectedLeadingButtonShapes()
                    options.lastIndex -> ButtonGroupDefaults.connectedTrailingButtonShapes()
                    else -> ButtonGroupDefaults.connectedMiddleButtonShapes()
                },
                contentPadding = PaddingValues(horizontal = 4.dp),
            ) {
                if (lead != null) {
                    lead(value)
                    Spacer(Modifier.width(8.dp))
                }
                Text(label, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

@Composable
fun Bar(title: String, onBack: () -> Unit, modifier: Modifier = Modifier, actions: @Composable RowScope.() -> Unit = {}) {
    val edges = LocalEdges.current
    TopAppBar({ Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis) }, modifier, { IconButton(Glyph.BACK, S.back, onClick = onBack) }, actions, windowInsets = WindowInsets(edges.left, edges.top, edges.right, 0.dp))
}

@Composable
fun WorkLine(on: Boolean, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().height(WavyProgressIndicatorDefaults.LinearContainerHeight)) { if (on) LinearWavyProgressIndicator(Modifier.fillMaxWidth()) }
}

@Composable
fun Dots(modifier: Modifier = Modifier) = LoadingIndicator(modifier.size(32.dp))

class Item(val glyph: Glyph?, val label: String, val on: Boolean? = null, val art: (@Composable () -> Unit)? = null, val run: () -> Unit)

@Composable
fun Menu(open: Boolean, onClose: () -> Unit, items: List<Item>) {
    DropdownMenuPopup(open, onClose) {
        DropdownMenuGroup(MenuDefaults.groupShapes()) {
            items.forEachIndexed { i, item ->
                val picture: (@Composable () -> Unit)? = item.art ?: item.glyph?.let { { Icon(it) } }
                val pick = {
                    item.run()
                    onClose()
                }
                if (item.on == null) DropdownMenuItem(pick, { Text(item.label) }, MenuDefaults.itemShape(i, items.size).shape, leadingIcon = picture)
                else CheckableDropdownMenuItem(item.on, { pick() }, { Text(item.label) }, MenuDefaults.itemShape(i, items.size), leadingIcon = picture, checkedLeadingIcon = { Icon(Glyph.CHECK) })
            }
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
    val shown = host.shown ?: return
    key(shown) { Sheet(shown) { host.drop(shown) } }
}

@Composable
private fun BoxScope.Sheet(sheet: SheetHost.Shown, onGone: () -> Unit) {
    val edges = LocalEdges.current
    val scope = rememberCoroutineScope()
    val state = rememberBottomSheetState(SheetValue.Hidden, setOf(SheetValue.Hidden, SheetValue.Expanded))
    val close: () -> Unit = { scope.launch { state.hide() }.invokeOnCompletion { if (!state.isVisible) onGone() } }
    val dark by animateFloatAsState(if (state.targetValue == SheetValue.Hidden) 0f else 1f, MaterialTheme.motionScheme.defaultEffectsSpec(), label = "scrim")
    LaunchedEffect(Unit) { state.show() }
    BackHandler(onBack = close)
    Scrim(S.close, Modifier.matchParentSize(), close, { dark })
    Box(Modifier.matchParentSize().aboveSheetKeys().padding(top = edges.top + 24.dp), contentAlignment = Alignment.TopCenter) {
        BottomSheet(state = state, onDismissRequest = onGone, contentWindowInsets = { WindowInsets(0) }) {
            Column(
                Modifier.fillMaxWidth().weight(1f, fill = false).verticalScroll(rememberScrollState()).padding(start = 20.dp + edges.left, end = 20.dp + edges.right, bottom = 20.dp + edges.bottom),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) { sheet.content(this, close) }
        }
    }
}

@Composable
private fun Modifier.aboveSheetKeys(): Modifier {
    val keys by rememberUpdatedState(LocalKeys.current)
    return layoutAbove { keys() }
}
