package com.marcusrosado.diablo.app.chat

import android.Manifest
import android.net.Uri
import androidx.activity.compose.PredictiveBackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.DpOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.util.lerp
import androidx.core.content.FileProvider
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.Words
import com.marcusrosado.diablo.core.hub.Attached
import java.io.File
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val ROUND = 44.dp

fun agentName(who: String?) = if (who == null) S.Agent.auto else Words.name(who)

private fun joined(before: String, added: String) = if (before.isEmpty() || added.isEmpty()) before + added else if (before.last().isWhitespace()) before + added else "$before $added"

@Composable
fun AgentDot(who: String?, modifier: Modifier = Modifier) {
    Row(modifier) {
        if (who != "milim") Box(Modifier.size(13.dp).background(Tint.diablo, CircleShape))
        if (who == null) Spacer(Modifier.width(0.dp))
        if (who != "diablo") Box(Modifier.offset(x = if (who == null) (-4).dp else 0.dp).size(13.dp).background(Tint.milim, CircleShape))
    }
}

@Composable
fun Composer(section: String, hint: String, modifier: Modifier = Modifier, where: List<String> = emptyList(), working: Boolean = false, onFocus: (Boolean) -> Unit = {}, onSent: () -> Unit = {}) {
    val diablo = LocalDiablo.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val draft = diablo.drafts[section]
    val agent by diablo.choices.agent
    val aloud by diablo.choices.aloud
    val ear = diablo.ear
    val hears = ear.phase.takeIf { ear.owner == section }
    var fault by remember { mutableStateOf<String?>(null) }
    var menu by remember { mutableStateOf(false) }
    var agents by remember { mutableStateOf(false) }
    var field by remember(section) { mutableStateOf(TextFieldValue(draft.text, TextRange(draft.text.length))) }
    if (field.text != draft.text) field = TextFieldValue(draft.text, TextRange(draft.text.length))
    var tall by remember(section) { mutableStateOf(false) }
    if (draft.text.isEmpty() && tall && hears == null) tall = false
    val focus = remember { FocusRequester() }
    val touches = remember { MutableInteractionSource() }
    val focused by touches.collectIsFocusedAsState()
    LaunchedEffect(focused) { onFocus(focused) }
    LaunchedEffect(fault) {
        if (fault != null) {
            delay(4_000)
            fault = null
        }
    }
    DisposableEffect(section) { onDispose { ear.drop(section) } }

    val add = { uris: List<Uri>, from: File? ->
        if (uris.isNotEmpty()) scope.launch {
            fault = when (diablo.drafts.add(section, uris)) {
                Refused.TOO_BIG -> S.Attach.tooBig
                Refused.EMPTY -> S.Attach.empty
                Refused.TOO_MANY -> S.Attach.tooMany
                null -> null
            }
            from?.delete()
        }
        Unit
    }
    var shot by rememberSaveable { mutableStateOf<String?>(null) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { took ->
        val at = shot
        if (took && at != null) add(listOf(FileProvider.getUriForFile(context, "${context.packageName}.files", File(at))), File(at))
    }
    val shoot = {
        val at = diablo.engine.copyFor("photo.jpg")
        shot = at.path
        runCatching { camera.launch(FileProvider.getUriForFile(context, "${context.packageName}.files", at)) }.onFailure { fault = S.Attach.cameraFailed }
        Unit
    }
    val mayShoot = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { if (it) shoot() else fault = S.Attach.cameraFailed }
    val photos = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(Drafts.MOST)) { add(it, null) }
    val files = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { add(it, null) }
    val dictate = {
        ear.open(section) { heard ->
            if (heard.text.isNotEmpty()) diablo.drafts.change(section) { it.copy(text = joined(it.text, heard.text)) } else if (!heard.why.isNullOrEmpty()) fault = heard.why
        }
    }
    val mayHear = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { if (it) dictate() else fault = S.Voice.mic }

    val send = {
        val out = diablo.drafts.take(section)
        if (!out.empty) {
            diablo.engine.send(out.text, section, out.files, where, out.reply, agent)
            onSent()
        }
    }
    val reply = draft.reply
    LaunchedEffect(reply?.id) { if (reply != null) runCatching { focus.requestFocus() } }
    PredictiveBackHandler(reply != null) { progress ->
        try {
            progress.collect {}
            diablo.drafts.change(section) { it.copy(reply = null) }
        } catch (e: CancellationException) {
            throw e
        }
    }

    val shown = if (hears != null && ear.words.isNotEmpty()) TextFieldValue(joined(draft.text, ear.words)) else field
    val edge by animateColorAsState(if (focused || hears != null) Tint.hisLine else Tint.line, label = "edge")
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        fault?.let { Say(it, Type.sub.ink(Tint.attention), Modifier.padding(horizontal = 16.dp)) }
        Column(Modifier.fillMaxWidth().clip(Shape.composer).background(Tint.raised).border(1.dp, edge, Shape.composer).padding(5.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (reply != null) Quote(reply, Modifier.padding(start = 10.dp, top = 6.dp)) { diablo.drafts.change(section) { it.copy(reply = null) } }
            if (draft.files.isNotEmpty()) Row(Modifier.horizontalScroll(rememberScrollState()).padding(6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (f in draft.files) Tile(f) { diablo.drafts.drop(section, f) }
            }
            val up by animateFloatAsState(if (tall) 1f else 0f, tween(180, easing = FastOutSlowInEasing), label = "up")
            Layout(content = {
                Box(Modifier.padding(horizontal = 8.dp, vertical = 9.dp), contentAlignment = Alignment.CenterStart) {
                    if (shown.text.isEmpty()) Say(hint, Type.chat.dim, lines = 1)
                    BasicTextField(
                        shown, { next ->
                            field = next
                            if (next.text != draft.text) diablo.drafts.change(section) { it.copy(text = next.text) }
                        },
                        Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = hint }, readOnly = hears != null, textStyle = Type.chat.ink(if (hears != null) Tint.sub else Tint.text),
                        cursorBrush = SolidColor(Tint.listening), maxLines = 7, interactionSource = touches, keyboardOptions = KeyboardOptions(KeyboardCapitalization.Sentences),
                        onTextLayout = { if (it.lineCount > 1) tall = true },
                    )
                }
                Box {
                    IconButton(Glyph.PLUS, S.Attach.attach, Modifier.graphicsLayer { rotationZ = if (menu) 45f else 0f }, size = ROUND) { menu = !menu }
                    DropdownMenu(menu, { menu = false }, offset = DpOffset(0.dp, (-6).dp), containerColor = Tint.press, shape = Shape.card) {
                        Choice(Glyph.CAMERA, S.Attach.camera) {
                            menu = false
                            mayShoot.launch(Manifest.permission.CAMERA)
                        }
                        Choice(Glyph.PICTURE, S.Attach.photos) {
                            menu = false
                            photos.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                        }
                        Choice(Glyph.FOLDER, S.Attach.files) {
                            menu = false
                            files.launch(arrayOf("*/*"))
                        }
                        DropdownMenuItem(
                            { Say(S.Voice.aloud, Type.row) }, { diablo.choices.setAloud(!aloud) }, leadingIcon = { Icon(Glyph.SPEAKER, tint = Tint.sub) },
                            trailingIcon = { Switch(aloud, null, Modifier.graphicsLayer { scaleX = 0.8f; scaleY = 0.8f }, colors = SwitchDefaults.colors(checkedTrackColor = Tint.listening, checkedThumbColor = Tint.bg)) },
                        )
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box {
                        Box(Modifier.size(38.dp, ROUND).clip(CircleShape).clickable { agents = true }.semantics { contentDescription = S.Agent.who(agentName(agent)) }, contentAlignment = Alignment.Center) { AgentDot(agent) }
                        DropdownMenu(agents, { agents = false }, containerColor = Tint.press, shape = Shape.card) {
                            for (who in listOf(null, "diablo", "milim")) DropdownMenuItem(
                                { Say(agentName(who), Type.row) },
                                {
                                    diablo.choices.setAgent(who)
                                    agents = false
                                },
                                leadingIcon = { Box(Modifier.width(24.dp), contentAlignment = Alignment.Center) { AgentDot(who) } },
                                trailingIcon = { if (who == agent) Icon(Glyph.CHECK, size = 18.dp) },
                            )
                        }
                    }
                    Mic(hears) { if (hears == Hears.LISTENING) ear.finish() else if (hears == null) if (ear.allowed) dictate() else mayHear.launch(Manifest.permission.RECORD_AUDIO) }
                    if (working && draft.empty) IconButton(Glyph.STOP, S.Chat.stopTurn, fill = Tint.press, size = ROUND, icon = 20.dp) { scope.launch { diablo.engine.stopTurn(section) } }
                    else IconButton(Glyph.SEND, S.send, fill = if (draft.empty) Tint.press else Tint.text, tint = if (draft.empty) Tint.dim else Tint.bg, size = ROUND, enabled = !draft.empty && hears == null, onClick = send)
                }
            }) { (text, plus, right), c ->
                val loose = Constraints()
                val p = plus.measure(loose)
                val r = right.measure(loose)
                val room = c.maxWidth - p.width - r.width
                val t = text.measure(Constraints(minWidth = if (tall) c.maxWidth else room, maxWidth = if (tall) c.maxWidth else room))
                val low = maxOf(t.height, r.height)
                val high = t.height + r.height
                val h = lerp(low, high, up)
                layout(c.maxWidth, h) {
                    t.place(lerp(p.width, 0, up), if (tall) 0 else h - r.height + (r.height - t.height) / 2)
                    p.place(0, h - p.height)
                    r.place(c.maxWidth - r.width, h - r.height)
                }
            }
        }
    }
}

@Composable
private fun Choice(glyph: Glyph, label: String, onClick: () -> Unit) = DropdownMenuItem({ Say(label, Type.row) }, onClick, leadingIcon = { Icon(glyph, tint = Tint.sub) })

@Composable
private fun Tile(file: Attached, onRemove: () -> Unit) {
    Box(Modifier.height(72.dp)) {
        if (file.picture) {
            val image = rememberPicture(file, 320).image
            if (image != null) Image(image, file.name, Modifier.size(72.dp).clip(Shape.field), contentScale = ContentScale.Crop) else Box(Modifier.size(72.dp).clip(Shape.field).background(Tint.press))
        } else Row(Modifier.fillMaxHeight().widthIn(max = 200.dp).clip(Shape.field).background(Tint.press).padding(start = 12.dp, end = 34.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(Glyph.FILE, tint = Tint.sub)
            Column {
                Say(file.name, Type.sub.strong, lines = 1)
                Say(size(file.size), Type.small.dim)
            }
        }
        Box(Modifier.align(Alignment.TopEnd).size(34.dp).clickable(onClickLabel = S.Attach.remove(file.name), onClick = onRemove), contentAlignment = Alignment.Center) {
            Box(Modifier.size(22.dp).background(Tint.bg.copy(alpha = 0.85f), CircleShape), contentAlignment = Alignment.Center) { Icon(Glyph.CLOSE, size = 13.dp, weight = 2.6f) }
        }
    }
}

@Composable
fun Mic(hears: Hears?, modifier: Modifier = Modifier, size: androidx.compose.ui.unit.Dp = ROUND, rest: Color = Color.Transparent, onClick: () -> Unit) {
    val still = reducedMotion()
    Box(modifier.size(size), contentAlignment = Alignment.Center) {
        if (hears == Hears.LISTENING && !still) {
            val t by rememberInfiniteTransition(label = "breath").animateFloat(0f, 1f, infiniteRepeatable(tween(1200), RepeatMode.Restart), label = "breath")
            Box(Modifier.size(size).graphicsLayer {
                alpha = 0.45f * (1 - t)
                scaleX = 1 + 0.45f * t
                scaleY = scaleX
            }.background(Tint.listening, CircleShape))
        }
        val on = hears == Hears.LISTENING
        if (hears == Hears.THINKING) Dots(Tint.listening, Modifier.graphicsLayer { scaleX = 0.7f; scaleY = 0.7f })
        else IconButton(if (on) Glyph.STOP else Glyph.MIC, if (on) S.Voice.dictateStop else S.Voice.dictate, size = size, icon = size / 2, fill = if (on) Tint.listening else rest, tint = if (on || rest != Color.Transparent) Tint.bg else Tint.sub, onClick = onClick)
    }
}
