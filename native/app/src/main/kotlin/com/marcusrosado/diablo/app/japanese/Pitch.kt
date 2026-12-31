package com.marcusrosado.diablo.app.japanese

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.room.Phrase
import com.marcusrosado.diablo.core.room.Shade
import com.marcusrosado.diablo.core.room.Tone

val Shade.ink: Color
    get() = when (this) {
        Shade.GREEN -> Tint.green
        Shade.YELLOW -> Tint.yellow
        Shade.RED -> Tint.red
        Shade.NEW -> Tint.listening
    }

private val Phrase.span: Float get() = moras.size + if (drop) 0.5f else 0f

fun runsOf(his: List<List<Pair<Float, Float>>>): List<List<Pair<Float, Float>>> {
    val out = ArrayList<List<Pair<Float, Float>>>()
    var run = ArrayList<Pair<Float, Float>>()
    his.forEachIndexed { at, points ->
        if (points.isEmpty() && run.isNotEmpty()) {
            out += run
            run = ArrayList()
        }
        for ((place, height) in points) run.add(at + place to height)
    }
    return if (run.isNotEmpty()) out + listOf(run) else out
}

@Composable
fun Pitch(phrases: List<Phrase>, ink: Color, modifier: Modifier = Modifier, widest: Dp = 62.dp, rise: Dp = 40.dp, playing: Int? = null, kana: (Int) -> Color? = { null }, onMora: ((Int) -> Unit)? = null) {
    BoxWithConstraints(modifier.fillMaxWidth()) {
        val gap = 18.dp
        val total = phrases.sumOf { it.span.toDouble() }.toFloat()
        val beside = (maxWidth - gap * (phrases.size - 1)) / total
        val each = if (beside >= 34.dp) minOf(widest, beside) else minOf(34.dp, maxWidth / phrases.maxOf { it.span })
        FlowRow(horizontalArrangement = Arrangement.spacedBy(gap), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            var before = 0
            for (phrase in phrases) {
                val first = before
                before += phrase.moras.size
                Column(Modifier.width(each * phrase.span)) {
                    val room = if (phrase.his.any { it.isNotEmpty() }) 22.dp else 6.dp
                    val grow = grown(phrase)
                    Canvas(Modifier.fillMaxWidth().height(rise + room * 2).semantics { contentDescription = phrase.moras.joinToString("") { it.kana } }) {
                        val w = each.toPx()
                        val top = room.toPx()
                        val tall = rise.toPx()
                        fun y(h: Float) = top + (1 - h) * tall
                        for (n in phrase.off) drawRoundRect(Tint.trouble.copy(alpha = 0.18f), Offset(n * w + 1.dp.toPx(), 0f), Size(w - 2.dp.toPx(), size.height), CornerRadius(8.dp.toPx()))
                        val path = Path()
                        phrase.moras.forEachIndexed { i, m ->
                            val h = y(if (m.high) 1f else 0f)
                            if (i == 0) path.moveTo(0f, h) else path.lineTo(i * w, h)
                            path.lineTo((i + 1) * w, h)
                        }
                        if (phrase.drop) {
                            path.lineTo(phrase.moras.size * w, y(0f))
                            path.lineTo((phrase.moras.size + 0.5f) * w, y(0f))
                        }
                        drawPath(path, ink, style = Stroke(5.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
                        for (run in runsOf(phrase.his)) {
                            if (run.size == 1) {
                                drawCircle(Tint.text, 3.dp.toPx(), Offset(run[0].first * w, y(run[0].second)))
                                continue
                            }
                            val voice = Path()
                            run.take((run.size * grow).toInt().coerceAtLeast(2)).forEachIndexed { i, (x, h) -> if (i == 0) voice.moveTo(x * w, y(h)) else voice.lineTo(x * w, y(h)) }
                            drawPath(voice, Tint.raised, style = Stroke(6.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
                            drawPath(voice, Tint.text, style = Stroke(3.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
                        }
                    }
                    Row {
                        phrase.moras.forEachIndexed { i, m ->
                            val on = playing == first + i
                            Box(
                                Modifier.width(each).heightIn(min = 36.dp).clip(Shape.field).background(if (on) Tint.text else Color.Transparent)
                                    .clickable(enabled = onMora != null, onClickLabel = S.Learn.playOne(m.kana), role = Role.Button) { onMora?.invoke(first + i) },
                                contentAlignment = Alignment.Center,
                            ) {
                                val size = (each.value / m.kana.length * 0.62f).coerceIn(12f, 26f)
                                Say(m.kana, Type.title.copy(fontSize = size.sp, lineHeight = (size * 1.25f).sp, textAlign = TextAlign.Center, color = if (on) Tint.bg else if (i in phrase.off) Tint.trouble else kana(first + i) ?: Tint.text), lines = 1)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun ToneView(tone: Tone, standard: String?) {
    val voice = LocalDiablo.current.lesson.voice
    val good = tone.result == "better" || tone.result == "right"
    val label = S.Learn.better[tone.result] ?: S.Learn.off[tone.kind]
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        label?.let { Say(it, Type.row.strong.ink(if (good) Tint.speaking else Tint.trouble)) }
        val mora = voice.playing?.takeIf { it.startsWith("model:${tone.model}:") }?.substringAfterLast(':')?.toIntOrNull()
        Pitch(tone.phrases, (tone.shade ?: Shade.NEW).ink, playing = mora, onMora = if (tone.model.isEmpty()) null else ({ voice.recording("model", tone.model, it) }))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Source(S.Learn.yours, Tint.text, voice.playing == "take:${tone.take}:", tone.take.isNotEmpty()) { voice.recording("take", tone.take) }
            Source(S.Learn.model(standard), (tone.shade ?: Shade.NEW).ink, voice.playing == "model:${tone.model}:", tone.model.isNotEmpty()) { voice.recording("model", tone.model) }
        }
    }
}

@Composable
private fun Source(label: String, ink: Color, playing: Boolean, can: Boolean, onClick: () -> Unit) {
    Row(
        Modifier.heightIn(min = 40.dp).clip(Shape.control).background(if (playing) Tint.hisLine else Tint.press).clickable(enabled = can, role = Role.Button, onClick = onClick).padding(horizontal = 13.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        if (can) Icon(if (playing) Glyph.STOP else Glyph.PLAY, tint = ink, size = 16.dp)
        Box(Modifier.size(16.dp, 4.dp).background(ink, CircleShape))
        Say(label, Type.sub.strong)
    }
}
