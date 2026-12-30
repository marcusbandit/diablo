package com.marcusrosado.diablo.app.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.Words
import com.marcusrosado.diablo.core.hub.ReplyLink

fun inkOf(who: String?) = if (who == "milim") Tint.milim else Tint.diablo

fun Modifier.stripe(ink: Color) = drawBehind {
    val w = 3.dp.toPx()
    drawRoundRect(ink, Offset.Zero, Size(w, size.height), CornerRadius(w / 2))
}.padding(start = 15.dp)

@Composable
fun Yours(content: @Composable ColumnScope.(most: Dp) -> Unit) = BoxWithConstraints(Modifier.fillMaxWidth()) {
    val most = maxWidth * 0.84f
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(6.dp)) { content(most) }
}

@Composable
fun Bubble(modifier: Modifier = Modifier, fill: Color = Tint.mine, edge: Color? = null, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier.clip(Shape.bubble).background(fill).let { if (edge != null) it.border(1.5.dp, edge, Shape.bubble) else it }.padding(horizontal = 16.dp, vertical = 11.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp), content = content,
    )
}

@Composable
fun Voiced(who: String?, modifier: Modifier = Modifier, named: Boolean = true, time: String = "", lit: Boolean = false, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxWidth().background(if (lit) Tint.raised else Tint.bg, Shape.field).stripe(inkOf(who)), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (named) Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Say(Words.name(who), Type.sub.strong.ink(inkOf(who)))
            if (time.isNotEmpty()) Say(time, Type.small.dim.tabular)
        }
        content()
    }
}

@Composable
fun Quote(link: ReplyLink, modifier: Modifier = Modifier, onClose: (() -> Unit)? = null) {
    val mine = link.speaker != "diablo" && link.speaker != "milim"
    val ink = if (mine) Tint.sub else inkOf(link.speaker)
    Row(modifier.stripe(ink), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f, fill = onClose != null)) {
            Say(if (mine) Words.YOU else Words.name(link.speaker), Type.small.strong.ink(ink), lines = 1)
            Say(link.excerpt, Type.sub.quiet, lines = 2)
        }
        if (onClose != null) IconButton(Glyph.CLOSE, S.Chat.cancelReply, tint = Tint.sub, onClick = onClose)
    }
}

@Composable
fun Asking(ink: Color, content: @Composable ColumnScope.() -> Unit) = Card(Modifier.fillMaxWidth(), fill = ink.wash, gap = 16.dp, content = content)

@Composable
fun Settled(asked: String, answer: String, right: Boolean?, judged: Boolean = false, trailing: @Composable () -> Unit = {}) {
    val ink = if (right == false) Tint.red else Tint.green
    Card(Modifier.fillMaxWidth(), fill = if (judged) ink.wash else Tint.raised) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Say(asked, Type.row)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    if (right != null) Icon(if (right) Glyph.CHECK else Glyph.CLOSE, tint = ink, size = 16.dp)
                    if (answer.isNotEmpty()) Say(answer, Type.sub.strong)
                }
            }
            trailing()
        }
    }
}
