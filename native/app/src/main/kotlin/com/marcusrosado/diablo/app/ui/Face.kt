package com.marcusrosado.diablo.app.ui

import android.os.SystemClock
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameMillis
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.assist.LiveHead
import com.marcusrosado.diablo.core.chat.Doing
import com.marcusrosado.diablo.face.FaceMood
import kotlinx.coroutines.delay

private fun Doing.mood() = when (this) {
    Doing.RESTING -> FaceMood.RESTING
    Doing.LISTENING -> FaceMood.LISTENING
    Doing.THINKING -> FaceMood.THINKING
    Doing.SPEAKING -> FaceMood.SPEAKING
    Doing.TROUBLE -> FaceMood.TROUBLE
}

@Composable
fun Head(doing: Doing, who: String, modifier: Modifier = Modifier, size: Dp = 30.dp) {
    val context = LocalContext.current.applicationContext
    val head = remember(who) { LiveHead(context, who) }
    val mood = doing.mood()
    var frame by remember { mutableLongStateOf(0L) }
    LaunchedEffect(head, mood) {
        while (true) {
            val now = SystemClock.uptimeMillis()
            val next = head.step(now, mood)
            withFrameMillis { frame++ }
            if (next > now) delay((next - now).coerceIn(16, 5_000))
        }
    }
    Canvas(modifier.size(size)) {
        if (frame >= 0) drawIntoCanvas { head.draw(it.nativeCanvas, mood, center.x, center.y, this.size.minDimension) }
    }
}
