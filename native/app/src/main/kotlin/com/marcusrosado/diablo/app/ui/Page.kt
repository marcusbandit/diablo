package com.marcusrosado.diablo.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.welcome.PairSheet
import com.marcusrosado.diablo.core.chat.Doing
import com.marcusrosado.diablo.core.engine.Link

@Composable
fun RoomPage(title: String, onBack: () -> Unit, actions: @Composable RowScope.() -> Unit = {}, foot: (@Composable () -> Unit)? = null, first: @Composable ColumnScope.(wide: Boolean) -> Unit, second: @Composable ColumnScope.(wide: Boolean) -> Unit) {
    val edges = LocalEdges.current
    Column(Modifier.fillMaxSize().background(Tint.bg).aboveKeys()) {
        Bar(title, onBack, actions = actions)
        BoxWithConstraints(Modifier.weight(1f).fillMaxWidth()) {
            val wide = maxWidth >= TWO_COLUMNS
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(start = 14.dp + edges.left, end = 14.dp + edges.right, top = 4.dp, bottom = 20.dp)) {
                if (wide) Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(14.dp)) { first(true) }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(14.dp)) { second(true) }
                } else Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                    first(false)
                    second(false)
                }
            }
        }
        if (foot != null) Box(Modifier.fillMaxWidth().padding(start = 12.dp + edges.left, end = 12.dp + edges.right, top = 8.dp, bottom = 8.dp)) { foot() }
    }
}

@Composable
fun Waits() {
    val engine = LocalDiablo.current.engine
    val sheet = LocalSheet.current
    val link = pick { it.link }
    Alone(if (link == Link.ONLINE || link == Link.STARTING) Doing.THINKING else Doing.TROUBLE) {
        when (link) {
            Link.OFFLINE -> BigButton(S.Link.reconnect, onClick = engine::reconnect)
            Link.UNPAIRED, Link.REFUSED -> BigButton(S.Pair.pair) { sheet.open { close -> PairSheet(close) } }
            else -> Dots()
        }
    }
}

@Composable
fun Alone(doing: Doing, words: String = "", modifier: Modifier = Modifier.padding(vertical = 72.dp), after: @Composable ColumnScope.() -> Unit = {}) {
    Column(modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(36.dp)) {
        Head(doing, "diablo", size = 96.dp)
        if (words.isNotEmpty()) Say(words, Type.head.copy(textAlign = TextAlign.Center))
        after()
    }
}

val TWO_COLUMNS = 640.dp

@Composable
fun Titled(title: String, modifier: Modifier = Modifier, trailing: @Composable () -> Unit = {}, content: @Composable ColumnScope.() -> Unit) {
    Card(modifier.fillMaxWidth(), gap = 14.dp) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Say(title, Type.row.strong, Modifier.weight(1f), lines = 1)
            trailing()
        }
        content()
    }
}

@Composable
fun Headed(title: String, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (title.isNotEmpty()) Say(title, Type.sub.strong.quiet)
        content()
    }
}

@Composable
fun Tile(glyph: Glyph, title: String, onClick: (() -> Unit)?, trailing: @Composable RowScope.() -> Unit = {}, content: @Composable ColumnScope.() -> Unit) {
    Card(Modifier.fillMaxWidth(), onClick = onClick, gap = 12.dp) {
        Row(Modifier.fillMaxWidth().heightIn(min = 24.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(9.dp)) {
            Icon(glyph, tint = Tint.sub, size = 19.dp)
            Say(title, Type.row.strong, Modifier.weight(1f), lines = 1)
            trailing()
        }
        content()
    }
}
