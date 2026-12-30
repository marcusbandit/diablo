package com.marcusrosado.diablo.app.meals

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.core.content.FileProvider
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.decode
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
fun MealComposer(rule: PhotoRule, onScan: () -> Unit) {
    val diablo = LocalDiablo.current
    val kitchen = diablo.kitchen
    val context = LocalContext.current
    val focus = LocalFocusManager.current
    val room = rule.most - kitchen.tray.size
    val shots = rememberShots(room, kitchen::trouble, kitchen::shrink) { kitchen.gather(it, rule.most) }
    val work = kitchen.work
    val scans = scansOn(room("components", "/v1/components").data)
    val gathering = kitchen.tray.isNotEmpty()
    val full = { kitchen.trouble(S.Food.most(rule.most)) }
    val mike = rememberMike(kitchen, { kitchen.trouble(S.Voice.mic) }) {
        diablo.ear.open(kitchen) { heard ->
            if (heard.text.isNotEmpty()) kitchen.words = joined(kitchen.words, heard.text) else if (!heard.why.isNullOrEmpty()) kitchen.trouble(heard.why)
        }
    }
    DisposableEffect(kitchen) { onDispose { diablo.ear.drop(kitchen) } }
    Composer(
        kitchen.words, { kitchen.words = it },
        hint = when {
            work == Kitchen.Work.LOOKING -> S.Food.looking
            work != null -> S.Food.estimating
            gathering -> S.Food.note
            else -> S.Food.placeholder
        },
        onSend = {
            focus.clearFocus()
            if (gathering) kitchen.look(rule.most) else kitchen.say()
        },
        sendLabel = if (gathering) S.Food.estimate else S.Food.log, ready = if (gathering) kitchen.shrinking == 0 else kitchen.words.isNotBlank(),
        busy = work != null, locked = work != null, onStop = if (work == Kitchen.Work.LOOKING) kitchen::stop else null, mike = mike,
        add = buildList {
            if (rule.on || gathering) {
                add(Item(Glyph.CAMERA, S.Food.photo) { if (room > 0) shots.take() else full() })
                add(Item(Glyph.PICTURE, S.Food.choose) { if (room > 0) shots.choose() else full() })
            }
            if (scans && !gathering) add(Item(Glyph.BARCODE, S.Food.scan, run = onScan))
        },
        tray = Tray(kitchen.tray.map { Attached(name = "photo.jpg", mediaType = "image/jpeg", local = it.file.path) }, { S.Food.removePhoto(it + 1) }, fixed = work != null) { at -> kitchen.tray.getOrNull(at)?.let(kitchen::drop) },
        fault = kitchen.fault,
        onFault = {
            if (kitchen.fault == S.Food.cameraSettings) runCatching { context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))) }
            kitchen.trouble(null)
        },
    )
}
