package com.marcusrosado.diablo.watch

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.wear.compose.material3.MaterialTheme
import androidx.wear.compose.material3.Text
import com.marcusrosado.diablo.watch.FaceRig.Mood

/**
 * One full round screen with his face as the whole of it: the ring at the edge, his face in the
 * middle, and, when there is something to read, his face rises and the words sit under it inside
 * the circle. The action, when there is one, is a pill at the bottom edge.
 */
@Composable
fun FaceStage(
    mood: Mood,
    still: Boolean,
    voice: () -> Float = { 0f },
    ring: () -> Float = voice,
    raised: Boolean = false,
    modifier: Modifier = Modifier,
    ink: Color? = null,
    words: (@Composable () -> Unit)? = null,
    action: (@Composable () -> Unit)? = null,
) {
    BoxWithConstraints(modifier.fillMaxSize().background(Color.Black)) {
        val s = minOf(maxWidth, maxHeight)
        val up by animateFloatAsState(if (raised) 1f else 0f, spring(dampingRatio = 0.85f, stiffness = 380f), label = "raise")
        val side = s * (0.66f - 0.24f * up)
        val centerY = s * (0.5f - 0.16f * up)
        EdgeRing(mood, ring, still, Modifier.fillMaxSize())
        DiabloFace(
            mood,
            voice,
            still,
            Modifier.size(side).align(Alignment.TopCenter).offset(y = centerY - side / 2),
            ink,
        )
        if (words != null) {
            Box(
                Modifier.align(Alignment.TopCenter).offset(y = s * 0.54f).width(s * 0.76f)
                    .height(if (action != null) s * 0.25f else s * 0.34f),
                contentAlignment = Alignment.TopCenter,
            ) { words() }
        }
        if (action != null) {
            Box(Modifier.align(Alignment.BottomCenter).padding(bottom = s * 0.035f)) { action() }
        }
    }
}

/** Words under his face: centred, clipped to the lines that fit the circle. */
@Composable
fun StageWords(text: String, color: Color = Ink.text, lines: Int = 3, big: Boolean = false, modifier: Modifier = Modifier) {
    AnimatedContent(text.replace(Regex("\\s+"), " ").trim(), transitionSpec = { fadeIn(tween(220)) togetherWith fadeOut(tween(160)) }, label = "words") { shown ->
        Text(
            shown,
            style = if (big) MaterialTheme.typography.titleMedium else MaterialTheme.typography.bodyMedium,
            color = color,
            textAlign = TextAlign.Center,
            maxLines = lines,
            overflow = TextOverflow.Ellipsis,
            modifier = modifier.fillMaxWidth(),
        )
    }
}

/** A large number to read off the watch and match on the phone. */
@Composable
fun StageNumber(digits: String, color: Color = Ink.text) {
    Text(
        digits.toList().joinToString(" "),
        fontSize = 26.sp,
        fontWeight = FontWeight.Medium,
        letterSpacing = 1.sp,
        color = color,
        textAlign = TextAlign.Center,
        modifier = Modifier.fillMaxWidth(),
    )
}

/** A pill at the bottom edge of the circle: a glyph and a short label. */
@Composable
fun StagePill(label: String, icon: Int? = null, fill: Color = Ink.raised, ink: Color = Ink.text, height: Dp = 34.dp, onClick: () -> Unit) {
    Row(
        Modifier
            .height(height)
            .clip(CircleShape)
            .background(fill)
            .clickable(onClick = onClick)
            .padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        if (icon != null) {
            androidx.wear.compose.material3.Icon(
                androidx.compose.ui.res.painterResource(icon),
                contentDescription = null,
                tint = ink,
                modifier = Modifier.size(18.dp),
            )
        }
        Text(label, color = ink, style = MaterialTheme.typography.labelMedium, maxLines = 1)
    }
}

/** A small round pill with a count, for things waiting on him. */
@Composable
fun CountPill(count: Int, onClick: () -> Unit) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        StagePill(count.toString(), R.drawable.ic_ask, fill = Ink.attention, ink = Ink.attentionInk, height = 30.dp, onClick = onClick)
    }
}
