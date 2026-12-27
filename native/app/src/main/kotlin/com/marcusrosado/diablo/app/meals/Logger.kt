package com.marcusrosado.diablo.app.meals

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.decode
import com.marcusrosado.diablo.app.chat.rememberPicture
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.room.PhotoRule
import com.marcusrosado.diablo.core.room.scansOn
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private const val LONG_EDGE = 1568

class Shots(val take: () -> Unit, val choose: () -> Unit)

@Composable
fun rememberShots(room: Int, onFault: (String) -> Unit, onBusy: (Int) -> Unit = {}, onPhotos: (List<File>) -> Unit): Shots {
    val context = LocalContext.current
    val activity = LocalActivity.current
    val engine = LocalDiablo.current.engine
    val scope = rememberCoroutineScope()
    val done by rememberUpdatedState(onPhotos)
    val failed by rememberUpdatedState(onFault)
    val busy by rememberUpdatedState(onBusy)
    val space by rememberUpdatedState(room)
    var at by rememberSaveable { mutableStateOf<String?>(null) }
    val shrink = { from: List<suspend () -> File?> ->
        busy(1)
        scope.launch {
            val small = try { withContext(Dispatchers.IO) {
                from.map { one ->
                    runCatching {
                        val file = one() ?: return@runCatching null
                        val image = decode(file, LONG_EDGE) ?: return@runCatching null
                        engine.copyFor("plate.jpg").also { out -> out.outputStream().use { image.compress(android.graphics.Bitmap.CompressFormat.JPEG, 85, it) } }.also { file.delete() }
                    }.getOrNull()
                }
            } } finally { busy(-1) }
            val kept = small.filterNotNull()
            if (kept.isNotEmpty()) done(kept)
            if (kept.size < small.size) failed(S.Food.photoFailed)
        }
        Unit
    }
    val copy = { uri: Uri ->
        suspend {
            engine.copyFor("picked.jpg").takeIf { out -> context.contentResolver.openInputStream(uri)?.use { input -> out.outputStream().use { input.copyTo(it) } } != null }
        }
    }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { took -> at?.takeIf { took }?.let { path -> shrink(listOf(suspend { File(path) })) } }
    val shoot = {
        val file = engine.copyFor("shot.jpg")
        at = file.path
        runCatching { camera.launch(FileProvider.getUriForFile(context, "${context.packageName}.files", file)) }.onFailure { failed(S.Attach.cameraFailed) }
        Unit
    }
    val may = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        if (it) shoot() else failed(if (activity?.shouldShowRequestPermissionRationale(Manifest.permission.CAMERA) == false) S.Food.cameraSettings else S.Food.cameraRefused)
    }
    val one = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri: Uri? -> if (uri != null) shrink(listOf(copy(uri))) }
    val many = rememberLauncherForActivityResult(remember(room) { ActivityResultContracts.PickMultipleVisualMedia(room.coerceIn(2, 100)) }) { uris: List<Uri> -> if (uris.isNotEmpty()) shrink(uris.map(copy)) }
    return remember {
        Shots(
            { if (context.checkSelfPermission(Manifest.permission.CAMERA) == android.content.pm.PackageManager.PERMISSION_GRANTED) shoot() else may.launch(Manifest.permission.CAMERA) },
            {
                val request = PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)
                if (space >= 2) many.launch(request) else one.launch(request)
            },
        )
    }
}

@Composable
fun Logger(rule: PhotoRule, onScan: () -> Unit) {
    val kitchen = LocalDiablo.current.kitchen
    val context = LocalContext.current
    val focus = LocalFocusManager.current
    val tray = kitchen.tray
    val room = rule.most - tray.size
    val shots = rememberShots(room, kitchen::trouble, kitchen::shrink) { kitchen.gather(it, rule.most) }
    val work = kitchen.work
    val scans = scansOn(room("components", "/v1/components").data)
    val gathering = tray.isNotEmpty()
    val send = {
        focus.clearFocus()
        if (gathering) kitchen.look(rule.most) else kitchen.say()
    }
    val full = { kitchen.trouble(S.Food.most(rule.most)) }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        kitchen.fault?.let { why ->
            Row(
                Modifier.fillMaxWidth().clip(Shape.control).background(Tint.attention.copy(alpha = 0.14f)).clickable(role = Role.Button) {
                    if (why == S.Food.cameraSettings) runCatching { context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))) }
                    kitchen.trouble(null)
                }.padding(horizontal = 16.dp, vertical = 11.dp),
            ) { Say(why, Type.sub.strong.ink(Tint.attention)) }
        }
        if (gathering) Tray(kitchen, rule.most)
        Row(Modifier.fillMaxWidth().heightIn(min = 56.dp).clip(Shape.composer).background(Tint.raised).padding(start = 18.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            if (work != null) {
                Dots(Tint.thinking)
                Say(if (work == Kitchen.Work.LOOKING) S.Food.looking else S.Food.estimating, Type.row, Modifier.weight(1f).padding(start = 12.dp), lines = 1)
                if (work == Kitchen.Work.LOOKING) IconButton(Glyph.CLOSE, S.cancel, onClick = kitchen::stop)
            } else {
                val hint = if (gathering) S.Food.note else S.Food.placeholder
                Box(Modifier.weight(1f).padding(vertical = 15.dp)) {
                    if (kitchen.words.isEmpty()) Say(hint, Type.row.dim, lines = 1)
                    BasicTextField(
                        kitchen.words, { kitchen.words = it }, Modifier.fillMaxWidth().semantics { contentDescription = hint }, textStyle = Type.row, cursorBrush = SolidColor(Tint.listening), maxLines = 4,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send), keyboardActions = KeyboardActions(onSend = { send() }),
                    )
                }
                if (scans && !gathering && kitchen.words.isBlank()) IconButton(Glyph.BARCODE, S.Food.scan, onClick = onScan)
                if (rule.on || gathering) {
                    IconButton(Glyph.CAMERA, S.Food.photo) { if (room > 0) shots.take() else full() }
                    IconButton(Glyph.PICTURE, S.Food.choose) { if (room > 0) shots.choose() else full() }
                }
                if (!gathering && kitchen.words.isNotBlank()) IconButton(Glyph.SEND, S.Food.log, tint = Tint.bg, fill = Tint.text, size = 44.dp, onClick = send)
            }
        }
    }
}

@Composable
private fun Tray(kitchen: Kitchen, most: Int) {
    val free = kitchen.work == null
    val focus = LocalFocusManager.current
    Row(Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised).padding(10.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(Modifier.weight(1f).horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            kitchen.tray.forEachIndexed { i, snap -> Tile(snap, i + 1, free) { kitchen.drop(snap) } }
        }
        BigButton(S.Food.estimate, enabled = free && kitchen.shrinking == 0) {
            focus.clearFocus()
            kitchen.look(most)
        }
    }
}

@Composable
private fun Tile(snap: Snap, n: Int, free: Boolean, onRemove: () -> Unit) {
    Box(Modifier.size(64.dp).alpha(if (free) 1f else 0.5f)) {
        val image = rememberPicture(Attached(name = "photo.jpg", mediaType = "image/jpeg", local = snap.file.path), 320).image
        if (image != null) Image(image, null, Modifier.fillMaxSize().clip(Shape.field), contentScale = ContentScale.Crop) else Box(Modifier.fillMaxSize().clip(Shape.field).background(Tint.press))
        if (free) Box(Modifier.align(Alignment.TopEnd).size(32.dp).clickable(onClickLabel = S.Food.removePhoto(n), role = Role.Button, onClick = onRemove).semantics { contentDescription = S.Food.removePhoto(n) }, contentAlignment = Alignment.Center) {
            Box(Modifier.size(22.dp).background(Tint.bg.copy(alpha = 0.85f), CircleShape), contentAlignment = Alignment.Center) { Icon(Glyph.CLOSE, size = 13.dp, weight = 2.6f) }
        }
    }
}
