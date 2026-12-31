package com.marcusrosado.diablo.app.japanese

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.intl.LocaleList
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.LineBreak
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.text.style.TextIndent
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.material3.Text
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.room.Example
import com.marcusrosado.diablo.core.room.Over
import com.marcusrosado.diablo.core.room.Paint
import kotlin.math.floor

private val JAPANESE = LocaleList("ja")
private val PHRASES = LineBreak(LineBreak.Strategy.HighQuality, LineBreak.Strictness.Normal, LineBreak.WordBreak.Phrase)
private const val LEAST = 10f
private const val KANJI = 0.88f
private const val KANA = 0.12f
private const val GAP = 0.06f

private val TextStyle.over: Float get() = maxOf(fontSize.value / 2, LEAST)

fun inked(text: String, paint: Paint): AnnotatedString = buildAnnotatedString {
    append(text)
    for (mark in paint.marks) if (mark.at < text.length) addStyle(SpanStyle(color = mark.shade.ink), mark.at, minOf(mark.end, text.length))
}

private fun TextStyle.under(over: List<Over>): TextStyle {
    if (over.isEmpty()) return copy(localeList = JAPANESE, lineBreak = PHRASES)
    val first = over.first()
    val wider = if (first.at == 0) (first.reading.length * this.over - first.end * fontSize.value) / 2 else 0f
    return copy(
        localeList = JAPANESE, lineBreak = PHRASES, lineHeight = (fontSize.value * 1.15f + this.over).sp, lineHeightStyle = LineHeightStyle(LineHeightStyle.Alignment.Bottom, LineHeightStyle.Trim.None),
        textIndent = TextIndent(firstLine = wider.coerceAtLeast(0f).sp),
    )
}

private fun Density.readings(over: List<Over>, laid: TextLayoutResult, style: TextStyle, measurer: TextMeasurer): List<Pair<TextLayoutResult, Offset>> {
    val out = ArrayList<Pair<TextLayoutResult, Offset>>()
    val em = style.fontSize.toPx()
    val small = style.copy(fontSize = style.over.sp, lineHeight = (style.over * 1.2f).sp, localeList = JAPANESE)
    val edge = laid.layoutInput.constraints.maxWidth.toFloat()
    var line = -1
    var free = 0f
    for (one in over) {
        if (one.end > laid.layoutInput.text.length) break
        var at = one.at
        while (at < one.end) {
            val row = laid.getLineForOffset(at)
            val end = minOf(one.end, laid.getLineEnd(row))
            if (end <= at) break
            fun part(offset: Int) = one.reading.length * (offset - one.at) / (one.end - one.at)
            val words = measurer.measure(one.reading.substring(part(at), part(end)), small.ink(one.shade?.ink ?: style.color), softWrap = false)
            if (row != line) {
                line = row
                free = 0f
            }
            val middle = (laid.getBoundingBox(at).left + laid.getBoundingBox(end - 1).right) / 2
            val x = (middle - words.size.width / 2f).coerceAtMost(edge - words.size.width).coerceAtLeast(free)
            out += words to Offset(x, laid.getLineBaseline(row) - (KANJI + GAP) * em - KANA * small.fontSize.toPx() - words.firstBaseline)
            free = x + words.size.width
            at = end
        }
    }
    return out
}

@Composable
fun Painted(text: String, paint: Paint?, style: TextStyle, modifier: Modifier = Modifier) {
    if (paint == null) return Say(text, style, modifier)
    val over = remember(text, paint) { paint.over(text) }
    val measurer = rememberTextMeasurer()
    var laid by remember { mutableStateOf<TextLayoutResult?>(null) }
    Text(
        remember(text, paint) { inked(text, paint) },
        modifier.drawWithCache {
            val all = laid?.let { readings(over, it, style, measurer) }.orEmpty()
            onDrawBehind { for ((words, at) in all) drawText(words, topLeft = at) }
        },
        style = remember(style, over) { style.under(over) }, onTextLayout = { laid = it },
    )
}

@Composable
fun PaintedFit(text: String, paint: Paint?, style: TextStyle, modifier: Modifier = Modifier, least: Int = 14) {
    if (paint == null) return Fit(text, style, modifier, least)
    BoxWithConstraints(modifier) {
        val measurer = rememberTextMeasurer()
        val room = constraints.maxWidth
        val sized = remember(text, paint, style, room, measurer) {
            val wide = measurer.measure(text, style.under(paint.over(text)), softWrap = false).size.width.coerceAtLeast(1)
            style.copy(fontSize = floor(style.fontSize.value * (room / wide.toFloat()).coerceAtMost(1f)).coerceAtLeast(least.toFloat()).sp)
        }
        Painted(text, paint, sized)
    }
}

@Composable
fun Clip(path: String, glyph: Glyph, label: String) {
    if (path.isEmpty()) return
    val voice = LocalDiablo.current.lesson.voice
    IconButton(if (voice.playing == path) Glyph.STOP else glyph, label, tint = Tint.text, fill = Tint.press) { voice.clip(path) }
}

@Composable
fun CouldNot(vararg keys: String) {
    val voice = LocalDiablo.current.lesson.voice
    DisposableEffect(keys.toList()) { onDispose { voice.forget(keys) } }
    if (voice.failed?.let { it in keys } == true) Say(S.Learn.playFailed, Type.sub.ink(Tint.trouble))
}

@Composable
fun ExampleList(all: List<Example>, shown: Int = all.size) {
    if (all.isEmpty()) return
    var whole by rememberSaveable(all.first().sentence) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        for (one in if (whole) all else all.take(shown)) Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f).padding(end = 8.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Painted(one.sentence, one.paint, Type.title)
                if (one.meaning.isNotEmpty()) Say(one.meaning, Type.sub.quiet)
                CouldNot(one.audio, one.slow)
            }
            Clip(one.audio, Glyph.PLAY, S.Learn.playOne(one.sentence))
            Clip(one.slow, Glyph.SLOW, S.Learn.playSlower(one.sentence))
        }
        if (!whole && all.size > shown) Chip(S.Learn.more(all.size - shown)) { whole = true }
    }
}
