package com.marcusrosado.diablo.app.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.marcusrosado.diablo.app.ui.Glyph
import com.marcusrosado.diablo.app.ui.Icon
import com.marcusrosado.diablo.app.ui.Shape
import com.marcusrosado.diablo.app.ui.Tint
import com.marcusrosado.diablo.app.ui.Type
import com.marcusrosado.diablo.app.ui.quiet
import com.marcusrosado.diablo.app.ui.strong
import com.marcusrosado.diablo.core.chat.Md
import com.marcusrosado.diablo.core.chat.Span
import com.marcusrosado.diablo.core.chat.parse

fun written(spans: List<Span>): AnnotatedString = buildAnnotatedString {
    for (s in spans) {
        val look = SpanStyle(
            fontWeight = if (s.bold) FontWeight.SemiBold else null, fontStyle = if (s.italic) FontStyle.Italic else null,
            textDecoration = if (s.strike) TextDecoration.LineThrough else null,
            fontFamily = if (s.code) FontFamily.Monospace else null, background = if (s.code) Tint.raised else androidx.compose.ui.graphics.Color.Unspecified,
            fontSize = if (s.code) 14.sp else androidx.compose.ui.unit.TextUnit.Unspecified,
        )
        val link = s.link?.takeIf { it.startsWith("http://") || it.startsWith("https://") || it.startsWith("mailto:") || it.startsWith("tel:") }
        if (link != null) withLink(LinkAnnotation.Url(link, TextLinkStyles(look.copy(color = Tint.listening, textDecoration = TextDecoration.Underline)))) { append(s.text) }
        else withStyle(look) { append(s.text) }
    }
}

@Composable
fun Markdown(text: String, modifier: Modifier = Modifier, style: TextStyle = Type.chat) {
    val blocks = remember(text) { parse(text) }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        var i = 0
        while (i < blocks.size) {
            val b = blocks[i]
            if (b is Md.Item) {
                val list = blocks.drop(i).takeWhile { it is Md.Item }.map { it as Md.Item }
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) { list.forEach { Item(it, style) } }
                i += list.size
            } else {
                Block(b, style)
                i++
            }
        }
    }
}

@Composable
private fun Block(b: Md, style: TextStyle) {
    when (b) {
        is Md.Paragraph -> if (b.quote) Quoted { Text(remember(b) { written(b.spans) }, style = style.quiet) } else Text(remember(b) { written(b.spans) }, style = style)
        is Md.Heading -> Text(remember(b) { written(b.spans) }, Modifier.padding(top = 4.dp), style = if (b.level <= 2) Type.title else style.strong)
        is Md.Code -> Code(b.text)
        is Md.Table -> Grid(b.head.map(::written), b.rows.map { it.map(::written) })
        Md.Rule -> Box(Modifier.fillMaxWidth().height(1.dp).background(Tint.line))
        is Md.Item -> Unit
    }
}

@Composable
private fun Quoted(content: @Composable () -> Unit) {
    Row(Modifier.height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.width(3.dp).fillMaxHeight().background(Tint.hisLine, CircleShape))
        content()
    }
}

@Composable
private fun Item(b: Md.Item, style: TextStyle) {
    Row(Modifier.padding(start = (b.depth * 18).dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        val checked = b.checked
        when {
            checked != null -> Box(
                Modifier.padding(top = 4.dp).size(18.dp).border(1.6.dp, if (checked) Tint.speaking else Tint.dim, RoundedCornerShape(5.dp)), contentAlignment = Alignment.Center,
            ) { if (checked) Icon(Glyph.CHECK, tint = Tint.speaking, size = 14.dp, weight = 3f) }
            b.ordered -> Text("${b.n}.", Modifier.widthIn(min = 18.dp), style = style.quiet)
            else -> Box(Modifier.padding(start = 4.dp, top = 10.dp, end = 4.dp).size(5.dp).background(Tint.sub, CircleShape))
        }
        Text(remember(b) { written(b.spans) }, Modifier.weight(1f), style = style)
    }
}

@Composable
fun Code(text: String) {
    Box(Modifier.fillMaxWidth().background(Tint.raised, Shape.field).horizontalScroll(rememberScrollState()).padding(14.dp)) {
        Text(text, style = Type.sub.copy(fontFamily = FontFamily.Monospace, lineHeight = 19.sp), softWrap = false)
    }
}

@Composable
fun Grid(head: List<AnnotatedString>, rows: List<List<AnnotatedString>>) {
    val count = maxOf(head.size, rows.maxOfOrNull { it.size } ?: 0)
    Row(Modifier.horizontalScroll(rememberScrollState())) {
        repeat(count) { c ->
            Column(Modifier.width(IntrinsicSize.Max).widthIn(max = 220.dp)) {
                if (head.isNotEmpty()) Cell(head.getOrNull(c), Type.sub.strong)
                rows.forEach { Cell(it.getOrNull(c), Type.sub.quiet) }
            }
        }
    }
}

@Composable
private fun Cell(text: AnnotatedString?, style: TextStyle) {
    Column(Modifier.fillMaxWidth().widthIn(max = 220.dp)) {
        Text(text ?: AnnotatedString(" "), Modifier.padding(end = 18.dp, top = 7.dp, bottom = 7.dp), style = style, maxLines = 1)
        Box(Modifier.fillMaxWidth().height(1.dp).background(Tint.line))
    }
}
