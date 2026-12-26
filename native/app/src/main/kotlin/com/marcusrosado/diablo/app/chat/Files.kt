package com.marcusrosado.diablo.app.chat

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.core.content.FileProvider
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.core.hub.Attached
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

private const val SIDE = 1600

val Attached.picture: Boolean get() = mediaType.startsWith("image/")

fun decode(file: File, side: Int = SIDE): Bitmap? = runCatching {
    ImageDecoder.decodeBitmap(ImageDecoder.createSource(file)) { decoder, info, _ ->
        val most = maxOf(info.size.width, info.size.height)
        if (most > side) decoder.setTargetSize((info.size.width * side / most).coerceAtLeast(1), (info.size.height * side / most).coerceAtLeast(1))
        decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
    }
}.getOrNull() ?: runCatching { BitmapFactory.decodeFile(file.path) }.getOrNull()

class Seen(val file: File?, val image: ImageBitmap?, val done: Boolean)

@Composable
fun rememberPicture(file: Attached, side: Int = SIDE): Seen {
    val engine = LocalDiablo.current.engine
    val seen by produceState(Seen(null, null, false), file.id, file.local, side) {
        val at = engine.file(file)
        value = Seen(at, at?.let { withContext(Dispatchers.IO) { decode(it, side) } }?.asImageBitmap(), true)
    }
    return seen
}

fun openFile(context: Context, file: File, type: String): Boolean {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", file)
    return launch(context, Intent(Intent.ACTION_VIEW).setDataAndType(uri, type.ifEmpty { "*/*" }).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
}

fun openLink(context: Context, url: String): Boolean = launch(context, Intent(Intent.ACTION_VIEW, Uri.parse(url)))

private fun launch(context: Context, intent: Intent): Boolean = try {
    context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    true
} catch (_: ActivityNotFoundException) {
    false
}
