package com.marcusrosado.diablo.app.ui

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.toggleableState
import androidx.compose.ui.state.ToggleableState
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

class Entry(
    val title: String = "", val sub: String = "", val key: Any? = null, val on: Boolean? = null, val many: Boolean = false, val flips: Boolean = false, val enabled: Boolean = true,
    val ink: Color = Color.Unspecified, val lines: Int = Int.MAX_VALUE, val says: String? = null,
    val lead: (@Composable () -> Unit)? = null, val trail: (@Composable RowScope.() -> Unit)? = null, val under: (@Composable ColumnScope.() -> Unit)? = null,
    val body: (@Composable () -> Unit)? = null, val run: (() -> Unit)? = null,
)

fun flip(title: String, on: Boolean, glyph: Glyph? = null, run: () -> Unit) = Entry(title, on = on, lead = glyph?.let { { Icon(it) } }, trail = { Switch(on, null) }, flips = true, run = run)

private val SIDE = 16.dp

@Composable
fun Entries(entries: List<Entry>, modifier: Modifier = Modifier, title: String = "", flat: Boolean = false, fill: Color = Tint.raised) {
    if (entries.isEmpty()) return
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (title.isNotEmpty()) Say(title, Type.sub.strong.quiet, Modifier.padding(horizontal = if (flat) 0.dp else 4.dp))
        Column((if (flat) Modifier.bleed(SIDE) else Modifier).fillMaxWidth().animateContentSize(MaterialTheme.motionScheme.fastSpatialSpec()), verticalArrangement = Arrangement.spacedBy(if (flat) 0.dp else ListItemDefaults.SegmentedGap)) {
            entries.forEachIndexed { i, entry -> key(entry.key ?: i) { Line(entry, i, entries.size, if (flat) Color.Transparent else fill, flat) } }
        }
    }
}

@Composable
private fun Line(e: Entry, at: Int, of: Int, fill: Color, flat: Boolean) {
    val shapes = if (flat) ListItemDefaults.shapes(shape = RectangleShape) else ListItemDefaults.segmentedShapes(at, of)
    val colors = ListItemDefaults.segmentedColors(containerColor = fill, disabledContainerColor = fill)
    val lead = e.lead ?: e.on?.takeIf { !e.flips }?.let { on -> { if (e.many) Checkbox(on, null) else RadioButton(on, null) } }
    val trail: (@Composable () -> Unit)? = e.trail?.let { { Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp), content = it) } }
    val sub: (@Composable () -> Unit)? = if (e.sub.isEmpty() && e.under == null) null else ({
        Column(Modifier.padding(top = if (e.sub.isEmpty()) 4.dp else 0.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (e.sub.isNotEmpty()) Text(e.sub, maxLines = e.lines, overflow = TextOverflow.Ellipsis)
            e.under?.invoke(this)
        }
    })
    val named: @Composable () -> Unit = e.body ?: { Say(e.title, Type.row.ink(if (e.ink == Color.Unspecified) LocalContentColor.current else e.ink), lines = e.lines) }
    val middle = Alignment.CenterVertically
    val run = e.run
    val meant = when {
        run == null -> Modifier
        e.flips -> Modifier.semantics {
            role = Role.Switch
            toggleableState = ToggleableState(e.on == true)
        }
        e.says != null -> Modifier.semantics {
            onClick(e.says) {
                run()
                true
            }
        }
        else -> Modifier
    }
    when {
        run == null -> SegmentedListItem(shapes, Modifier, e.enabled, lead, trail, null, sub, middle, colors, content = named)
        e.on == null || e.flips -> SegmentedListItem(run, shapes, meant, e.enabled, lead, trail, null, sub, middle, colors = colors, content = named)
        e.many -> SegmentedListItem(checked = e.on, onCheckedChange = { run() }, shapes, Modifier, e.enabled, lead, trail, null, sub, middle, colors = colors, content = named)
        else -> SegmentedListItem(selected = e.on, onClick = run, shapes, Modifier, e.enabled, lead, trail, null, sub, middle, colors = colors, content = named)
    }
}
