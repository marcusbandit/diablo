package com.marcusrosado.diablo.app.ui

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Image
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.PressInteraction
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.dp
import androidx.compose.ui.util.lerp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.Hears
import com.marcusrosado.diablo.app.chat.picture
import com.marcusrosado.diablo.app.chat.rememberPicture
import com.marcusrosado.diablo.app.chat.size
import com.marcusrosado.diablo.core.hub.Attached

private val LEAST = 144.dp

class Mike(val hears: Hears?, val words: String, val tap: () -> Unit, val cancel: () -> Unit)

@Composable
fun rememberMike(owner: Any, onRefused: () -> Unit, onCancel: (() -> Unit)? = null, hear: () -> Unit): Mike {
    val ear = LocalDiablo.current.ear
    val may = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { if (it) hear() else onRefused() }
    val hears = ear.phase.takeIf { ear.owner == owner }
    val tap = {
        if (hears == Hears.LISTENING) ear.finish() else if (hears == null) if (ear.allowed) hear() else may.launch(Manifest.permission.RECORD_AUDIO)
    }
    return Mike(hears, if (hears != null) ear.words else "", tap, onCancel ?: { ear.drop(owner) })
}

fun joined(before: String, added: String) = if (before.isEmpty() || added.isEmpty() || before.last().isWhitespace()) before + added else "$before $added"

class Tray(val files: List<Attached>, val removeLabel: (Int) -> String, val fixed: Boolean = false, val remove: (Int) -> Unit)

@Composable
fun Composer(
    text: String, onText: (String) -> Unit, hint: String, onSend: () -> Unit, modifier: Modifier = Modifier,
    sendLabel: String = S.send, ready: Boolean = text.isNotBlank(), sendKey: Boolean = true,
    busy: Boolean = false, locked: Boolean = false, onStop: (() -> Unit)? = null,
    mike: Mike? = null, add: List<Item> = emptyList(), tray: Tray? = null,
    fault: String? = null, onFault: () -> Unit = {},
    focus: FocusRequester = remember { FocusRequester() }, onFocus: (Boolean) -> Unit = {}, onTouch: () -> Unit = {},
    above: (@Composable () -> Unit)? = null, tools: @Composable RowScope.() -> Unit = {},
) {
    var field by remember { mutableStateOf(TextFieldValue(text, TextRange(text.length))) }
    if (field.text != text) field = TextFieldValue(text, TextRange(text.length))
    val hears = mike?.hears
    val sends = ready && (!busy || onStop != null)
    val shown = if (locked) TextFieldValue() else if (mike != null && mike.words.isNotEmpty()) TextFieldValue(joined(text, mike.words)) else field
    var tall by remember { mutableStateOf(false) }
    if (shown.text.isEmpty() && tall) tall = false
    var menu by remember { mutableStateOf(false) }
    val touches = remember { MutableInteractionSource() }
    val focused by touches.collectIsFocusedAsState()
    val touched by rememberUpdatedState(onTouch)
    LaunchedEffect(focused) { onFocus(focused) }
    LaunchedEffect(touches) { touches.interactions.collect { if (it is PressInteraction.Press) touched() } }

    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (fault != null) Surface(onFault, Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large, color = Tint.scheme.errorContainer, contentColor = Tint.scheme.onErrorContainer) {
            Text(fault, Modifier.padding(horizontal = 16.dp, vertical = 12.dp), style = MaterialTheme.typography.bodyMedium)
        }
        Surface(Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.extraLarge, color = Tint.scheme.surfaceContainerHigh) {
            Column(Modifier.padding(4.dp)) {
                above?.let { Box(Modifier.padding(start = 12.dp, top = 8.dp, bottom = 4.dp)) { it() } }
                if (tray != null && tray.files.isNotEmpty()) Row(Modifier.horizontalScroll(rememberScrollState()).padding(8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    tray.files.forEachIndexed { i, file -> Tile(file, tray.removeLabel(i), tray.fixed) { tray.remove(i) } }
                }
                val wrap by animateFloatAsState(if (tall) 1f else 0f, MaterialTheme.motionScheme.fastEffectsSpec(), label = "wrap")
                val turn by animateFloatAsState(if (menu) 45f else 0f, MaterialTheme.motionScheme.fastSpatialSpec(), label = "turn")
                Layout(content = {
                    BasicTextField(
                        shown, { next ->
                            field = next
                            if (next.text != text) onText(next.text)
                        },
                        Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = hint }, readOnly = locked || hears != null,
                        textStyle = Type.chat.ink(if (hears != null) Tint.sub else Tint.text), cursorBrush = SolidColor(Tint.accent), maxLines = 7, interactionSource = touches,
                        keyboardOptions = KeyboardOptions(KeyboardCapitalization.Sentences, imeAction = if (sendKey) ImeAction.Send else ImeAction.Default), keyboardActions = KeyboardActions(onSend = { if (sends) onSend() }),
                        onTextLayout = { if (it.lineCount > 1) tall = true },
                        decorationBox = { inner ->
                            TextFieldDefaults.DecorationBox(
                                shown.text, inner, true, false, VisualTransformation.None, touches, placeholder = { Text(if (hears != null) S.Voice.listening else hint, maxLines = 1) },
                                contentPadding = PaddingValues(start = if (add.isEmpty()) 14.dp else 4.dp, end = 8.dp, top = 12.dp, bottom = 12.dp), container = {},
                            )
                        },
                    )
                    Box {
                        if (add.isNotEmpty()) {
                            IconButton(Glyph.PLUS, S.Attach.attach, Modifier.graphicsLayer { rotationZ = turn }, enabled = !locked) { menu = true }
                            Menu(menu, { menu = false }, add)
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (hears == null) tools()
                        if (hears != null) {
                            IconButton(Glyph.CLOSE, S.cancel, onClick = mike.cancel)
                            if (hears == Hears.LISTENING) IconButton(Glyph.STOP, S.Voice.dictateStop, tint = Tint.scheme.onPrimary, fill = Tint.scheme.primary, onClick = mike.tap) else Busy()
                        } else {
                            if (mike != null && !locked) IconButton(Glyph.MIC, S.Voice.dictate, onClick = mike.tap)
                            if (busy && onStop != null && (locked || !ready)) IconButton(Glyph.STOP, S.Chat.stopTurn, tint = Tint.scheme.onSecondaryContainer, fill = Tint.scheme.secondaryContainer, onClick = onStop)
                            else if (busy && (locked || onStop == null)) Busy()
                            else IconButton(Glyph.SEND, sendLabel, tint = Tint.scheme.onPrimary, fill = Tint.scheme.primary, enabled = sends, onClick = onSend)
                        }
                    }
                }) { (words, plus, right), limits ->
                    val loose = Constraints()
                    val p = plus.measure(loose)
                    val r = right.measure(loose)
                    val room = (limits.maxWidth - p.width - r.width).coerceAtLeast(0)
                    val apart = tall || room < LEAST.roundToPx()
                    val at = if (room < LEAST.roundToPx()) 1f else wrap
                    val inset = if (add.isEmpty()) 0 else 10.dp.roundToPx()
                    val w = words.measure(Constraints.fixedWidth(if (apart) limits.maxWidth - inset else room))
                    val h = lerp(maxOf(w.height, r.height), w.height + r.height, at)
                    layout(limits.maxWidth, h) {
                        w.place(lerp(p.width, inset, at), if (apart) 0 else h - r.height + (r.height - w.height) / 2)
                        p.place(0, h - p.height)
                        r.place(limits.maxWidth - r.width, h - r.height)
                    }
                }
            }
        }
    }
}

@Composable
private fun Busy() = Box(Modifier.size(48.dp), contentAlignment = Alignment.Center) { Dots() }

@Composable
private fun Tile(file: Attached, removeLabel: String, fixed: Boolean, onRemove: () -> Unit) {
    Box(Modifier.height(72.dp).alpha(if (fixed) 0.5f else 1f)) {
        if (file.picture) Surface(Modifier.size(72.dp), shape = MaterialTheme.shapes.medium, color = Tint.press) {
            rememberPicture(file, 320).image?.let { Image(it, file.name, contentScale = ContentScale.Crop) }
        } else Surface(Modifier.fillMaxHeight().widthIn(max = 216.dp), shape = MaterialTheme.shapes.medium, color = Tint.press) {
            Row(Modifier.padding(start = 12.dp, end = 44.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Glyph.FILE, tint = Tint.sub)
                Column {
                    Say(file.name, Type.sub.strong, lines = 1)
                    Say(size(file.size), Type.small.quiet)
                }
            }
        }
        if (!fixed) Surface(onRemove, Modifier.align(Alignment.TopEnd).semantics { contentDescription = removeLabel }, shape = MaterialTheme.shapes.extraLarge, color = Color.Transparent) {
            Box(Modifier.padding(4.dp)) { Surface(shape = MaterialTheme.shapes.extraLarge, color = Tint.bg.copy(alpha = 0.85f), contentColor = Tint.text) { Icon(Glyph.CLOSE, Modifier.padding(4.dp), size = 16.dp) } }
        }
    }
}
