package com.marcusrosado.diablo.watch

import android.app.RemoteInput
import android.view.inputmethod.EditorInfo
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.wear.compose.material3.Icon
import androidx.wear.input.RemoteInputIntentHelper
import androidx.wear.input.wearableExtender

private const val INPUT_KEY = "text"

/** Opens the watch's own text input (keyboard, handwriting or voice) and hands back what he entered. */
@Composable
fun rememberTextInput(label: String, onText: (String) -> Unit): () -> Unit {
    val current = rememberUpdatedState(onText)
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val data = result.data ?: return@rememberLauncherForActivityResult
        val text = RemoteInput.getResultsFromIntent(data)?.getCharSequence(INPUT_KEY)?.toString()
        if (!text.isNullOrBlank()) current.value(text.trim())
    }
    return {
        val intent = RemoteInputIntentHelper.createActionRemoteInputIntent()
        val input = RemoteInput.Builder(INPUT_KEY)
            .setLabel(label)
            .wearableExtender {
                setEmojisAllowed(false)
                setInputActionType(EditorInfo.IME_ACTION_SEND)
            }
            .build()
        RemoteInputIntentHelper.putRemoteInputsExtra(intent, listOf(input))
        launcher.launch(intent)
    }
}

@Composable
fun Glyph(id: Int, description: String? = null, size: Dp = 24.dp) {
    Icon(painterResource(id), contentDescription = description, modifier = Modifier.size(size))
}

/** His face on the paper-white disc of the app icon. */
@Composable
fun Face(size: Dp = 52.dp, modifier: Modifier = Modifier) {
    Box(modifier.size(size).clip(CircleShape).background(Color(0xFFF2F1EE)), contentAlignment = Alignment.Center) {
        Image(painterResource(R.drawable.face), contentDescription = null, modifier = Modifier.size(size * 0.78f))
    }
}
