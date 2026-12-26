package com.marcusrosado.diablo.app.meals

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.Do
import com.marcusrosado.diablo.app.chat.decode
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.room.scansOn
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class Shots(val take: () -> Unit, val choose: () -> Unit)

@Composable
fun rememberShots(onFault: (String) -> Unit, onPhoto: (File) -> Unit): Shots {
    val context = LocalContext.current
    val engine = LocalDiablo.current.engine
    val scope = rememberCoroutineScope()
    val done by rememberUpdatedState(onPhoto)
    val failed by rememberUpdatedState(onFault)
    var at by rememberSaveable { mutableStateOf<String?>(null) }
    val shrink = { from: suspend () -> File? ->
        scope.launch {
            val small = withContext(Dispatchers.IO) {
                runCatching {
                    val file = from() ?: return@runCatching null
                    val image = decode(file) ?: return@runCatching null
                    engine.copyFor("plate.jpg").also { out -> out.outputStream().use { image.compress(android.graphics.Bitmap.CompressFormat.JPEG, 85, it) } }.also { file.delete() }
                }.getOrNull()
            }
            if (small == null) failed(S.Food.photoFailed) else done(small)
        }
        Unit
    }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { took -> at?.takeIf { took }?.let { path -> shrink { File(path) } } }
    val shoot = {
        val file = engine.copyFor("shot.jpg")
        at = file.path
        runCatching { camera.launch(FileProvider.getUriForFile(context, "${context.packageName}.files", file)) }.onFailure { failed(S.Attach.cameraFailed) }
        Unit
    }
    val may = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { if (it) shoot() else failed(S.Attach.cameraFailed) }
    val library = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri: Uri? ->
        if (uri != null) shrink {
            engine.copyFor("picked.jpg").also { out -> context.contentResolver.openInputStream(uri)?.use { it.copyTo(out.outputStream()) } ?: return@shrink null }
        }
    }
    return remember {
        Shots({ if (context.checkSelfPermission(android.Manifest.permission.CAMERA) == android.content.pm.PackageManager.PERMISSION_GRANTED) shoot() else may.launch(android.Manifest.permission.CAMERA) }, { library.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) })
    }
}

@Composable
fun Logger(onScan: () -> Unit) {
    val kitchen = LocalDiablo.current.kitchen
    val sheet = LocalSheet.current
    val focus = LocalFocusManager.current
    val shots = rememberShots(kitchen::trouble, kitchen::look)
    val work = kitchen.work
    val scans = scansOn(room("components", "/v1/components").data)
    val send = {
        focus.clearFocus()
        kitchen.say()
    }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        kitchen.fault?.let {
            Row(Modifier.fillMaxWidth().clip(Shape.control).background(Tint.attention.copy(alpha = 0.14f)).clickable(role = Role.Button) { kitchen.trouble(null) }.padding(horizontal = 16.dp, vertical = 11.dp)) { Say(it, Type.sub.strong.ink(Tint.attention)) }
        }
        Row(Modifier.fillMaxWidth().heightIn(min = 56.dp).clip(Shape.composer).background(Tint.raised).padding(start = 18.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            if (work != null) {
                Dots(Tint.thinking)
                Say(if (work == Kitchen.Work.LOOKING) S.Food.looking else S.Food.estimating, Type.row, Modifier.weight(1f).padding(start = 12.dp), lines = 1)
                if (work == Kitchen.Work.LOOKING) IconButton(Glyph.CLOSE, S.cancel, onClick = kitchen::stop)
            } else {
                Box(Modifier.weight(1f).padding(vertical = 15.dp)) {
                    if (kitchen.words.isEmpty()) Say(S.Food.placeholder, Type.row.dim, lines = 1)
                    BasicTextField(
                        kitchen.words, { kitchen.words = it }, Modifier.fillMaxWidth().semantics { contentDescription = S.Food.placeholder }, textStyle = Type.row, cursorBrush = SolidColor(Tint.listening), maxLines = 4,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send), keyboardActions = KeyboardActions(onSend = { send() }),
                    )
                }
                if (kitchen.words.isBlank()) {
                    if (scans) IconButton(Glyph.BARCODE, S.Food.scan, onClick = onScan)
                    IconButton(Glyph.CAMERA, S.Food.photo) {
                        sheet.open { close ->
                            Do(Glyph.CAMERA, S.Food.photo) {
                                close()
                                shots.take()
                            }
                            Do(Glyph.PICTURE, S.Food.library) {
                                close()
                                shots.choose()
                            }
                        }
                    }
                } else IconButton(Glyph.SEND, S.Food.log, tint = Tint.bg, fill = Tint.text, size = 44.dp, onClick = send)
            }
        }
    }
}
