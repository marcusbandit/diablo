package com.marcusrosado.diablo.app.meals

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.compose.CameraXViewfinder
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.ExperimentalGetImage
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.core.SurfaceRequest
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.lifecycle.awaitInstance
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.mlkit.vision.barcode.BarcodeScannerOptions
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import com.marcusrosado.diablo.app.ui.*
import java.util.concurrent.Executors
import kotlinx.coroutines.awaitCancellation

private val KINDS = mapOf(Barcode.FORMAT_EAN_13 to "ean13", Barcode.FORMAT_EAN_8 to "ean8", Barcode.FORMAT_UPC_A to "upc_a", Barcode.FORMAT_UPC_E to "upc_e", Barcode.FORMAT_QR_CODE to "qr")

@Composable
fun Finder(modifier: Modifier = Modifier, onCode: (String, String) -> Unit) {
    val context = LocalContext.current
    val activity = LocalActivity.current
    val held = { context.checkSelfPermission(Manifest.permission.CAMERA) == android.content.pm.PackageManager.PERMISSION_GRANTED }
    var allowed by remember { mutableStateOf(held()) }
    var never by remember { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        allowed = it
        never = !it && activity?.shouldShowRequestPermissionRationale(Manifest.permission.CAMERA) == false
    }
    LifecycleResumeEffect(Unit) {
        allowed = held()
        onPauseOrDispose {}
    }
    Box(modifier.fillMaxWidth().clip(Shape.card).background(Color.Black), contentAlignment = Alignment.Center) {
        if (allowed) Live(onCode) else Column(Modifier.fillMaxSize().background(Tint.raised).padding(24.dp), verticalArrangement = Arrangement.spacedBy(18.dp, Alignment.CenterVertically), horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(Glyph.BARCODE, tint = Tint.listening, size = 64.dp)
            Say(S.Pack.payoff, Type.title.copy(textAlign = TextAlign.Center))
            BigButton(if (never) S.Pack.settings else S.Pack.allow) {
                if (never) context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))) else ask.launch(Manifest.permission.CAMERA)
            }
        }
    }
}

@androidx.annotation.OptIn(ExperimentalGetImage::class)
@Composable
private fun BoxScope.Live(onCode: (String, String) -> Unit) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val tell by rememberUpdatedState(onCode)
    var request by remember { mutableStateOf<SurfaceRequest?>(null) }
    var camera by remember { mutableStateOf<Camera?>(null) }
    var lit by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    LaunchedEffect(owner) {
        val eye = Executors.newSingleThreadExecutor()
        val reader = BarcodeScanning.getClient(BarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_EAN_13, Barcode.FORMAT_EAN_8, Barcode.FORMAT_UPC_A, Barcode.FORMAT_UPC_E, Barcode.FORMAT_QR_CODE).build())
        val provider = runCatching { ProcessCameraProvider.awaitInstance(context) }.getOrNull()
        if (provider == null) {
            failed = true
            return@LaunchedEffect
        }
        val preview = Preview.Builder().build().apply { setSurfaceProvider { request = it } }
        val frames = ImageAnalysis.Builder().setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST).build()
        frames.setAnalyzer(eye) { proxy ->
            val image = proxy.image ?: return@setAnalyzer proxy.close()
            reader.process(InputImage.fromMediaImage(image, proxy.imageInfo.rotationDegrees))
                .addOnSuccessListener { codes -> codes.firstOrNull { !it.rawValue.isNullOrEmpty() }?.let { tell(it.rawValue!!, KINDS[it.format].orEmpty()) } }
                .addOnCompleteListener { proxy.close() }
        }
        try {
            camera = runCatching { provider.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, preview, frames) }.onFailure { failed = true }.getOrNull()
            awaitCancellation()
        } finally {
            provider.unbind(preview, frames)
            reader.close()
            eye.shutdown()
        }
    }
    if (failed) Say(S.Attach.cameraFailed, Type.title) else request?.let { CameraXViewfinder(it, Modifier.fillMaxSize()) }
    if (!failed) Canvas(Modifier.fillMaxSize()) {
        val w = size.width * 0.74f
        val h = minOf(size.height * 0.5f, w * 0.6f)
        val x = (size.width - w) / 2
        val y = (size.height - h) / 2
        val arm = 26.dp.toPx()
        for ((cx, cy, dx, dy) in listOf(listOf(x, y, 1f, 1f), listOf(x + w, y, -1f, 1f), listOf(x, y + h, 1f, -1f), listOf(x + w, y + h, -1f, -1f))) {
            val corner = Path().apply {
                moveTo(cx + arm * dx, cy)
                lineTo(cx, cy)
                lineTo(cx, cy + arm * dy)
            }
            drawPath(corner, Color.White, style = Stroke(4.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
        drawLine(Tint.surplus, Offset(x + 14.dp.toPx(), y + h / 2), Offset(x + w - 14.dp.toPx(), y + h / 2), 2.dp.toPx(), StrokeCap.Round)
    }
    if (camera?.cameraInfo?.hasFlashUnit() == true) IconButton(Glyph.FLASH, S.Pack.torch, Modifier.align(Alignment.BottomEnd).padding(12.dp), tint = if (lit) Tint.bg else Color.White, fill = if (lit) Color.White else Color(0x99000000)) {
        lit = !lit
        camera?.cameraControl?.enableTorch(lit)
    }
}
