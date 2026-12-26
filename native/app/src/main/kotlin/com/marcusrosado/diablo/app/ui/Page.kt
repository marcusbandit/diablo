package com.marcusrosado.diablo.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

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
        if (foot != null) Box(Modifier.fillMaxWidth().padding(start = 14.dp + edges.left, end = 14.dp + edges.right, top = 8.dp, bottom = 10.dp)) { foot() }
    }
}

val TWO_COLUMNS = 640.dp

@Composable
fun Titled(title: String, modifier: Modifier = Modifier, trailing: @Composable () -> Unit = {}, content: @Composable ColumnScope.() -> Unit) {
    Card(modifier.fillMaxWidth(), gap = 14.dp) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
            Say(title, Type.row.strong, Modifier.weight(1f), lines = 1)
            trailing()
        }
        content()
    }
}
