package com.marcusrosado.diablo.app.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.Ask
import com.marcusrosado.diablo.core.chat.collect
import com.marcusrosado.diablo.core.chat.ready
import com.marcusrosado.diablo.core.chat.taskLine
import com.marcusrosado.diablo.core.chat.toggle
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.hub.Approval
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

class Answers(private val engine: Engine, private val scope: CoroutineScope) {
    val failed = mutableStateMapOf<String, String>()
    val busy = mutableStateMapOf<String, Boolean>()

    fun give(ask: Ask, picked: List<Int>, words: String = "", always: Boolean = false, then: (Boolean) -> Unit = {}) {
        if (busy[ask.key] == true) return
        busy[ask.key] = true
        failed.remove(ask.key)
        scope.launch {
            val why = tell(ask, picked, words, always)
            if (why != null) failed[ask.key] = why
            busy.remove(ask.key)
            then(why == null)
        }
    }

    private suspend fun tell(ask: Ask, picked: List<Int>, words: String, always: Boolean): String? {
        val question = ask.from
        if (question != null) return engine.answer(question, if (always && ask.always != null) listOf(ask.always!!) else picked, if (ask.words) words.trim() else "", always)
        val card = ask.card
        if (card != null && words.isBlank() && picked.size == 1 && ask.options.getOrNull(picked[0])?.dismiss == true) return engine.dismissTask(card)
        engine.send(taskLine(ask, picked, words), ask.section, answers = ask.key)
        return null
    }
}

@Composable
fun rememberAsks(): List<Ask> = pick { collect(it) }

@Composable
fun Approves(approval: Approval, brief: Boolean) {
    if (approval.fields.isEmpty() && (brief || approval.body.isEmpty())) return
    Column(verticalArrangement = Arrangement.spacedBy(if (brief) 4.dp else 10.dp)) {
        for ((label, value) in approval.fields) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Say(label, Type.sub.dim, Modifier.width(84.dp), lines = if (brief) 1 else 3)
                Say(value, if (brief) Type.sub.quiet else Type.body, Modifier.weight(1f), lines = if (brief) 1 else Int.MAX_VALUE)
            }
        }
        if (!brief && approval.body.isNotEmpty()) Say(approval.body, Type.body.quiet, Modifier.fillMaxWidth().clip(Shape.field).background(Tint.raised).padding(14.dp))
    }
}

@Composable
fun AskRow(ask: Ask, modifier: Modifier = Modifier, kind: Boolean = true) {
    val answers = LocalDiablo.current.answers
    val sheet = LocalSheet.current
    val busy = answers.busy[ask.key] == true
    val open = { at: Int? -> sheet.open { close -> AskSheet(ask, at, close) } }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Column(Modifier.fillMaxWidth().touch { open(null) }, verticalArrangement = Arrangement.spacedBy(4.dp)) {
            if (kind) Say(ask.kind, Type.small.strong.ink(Tint.attention), lines = 1)
            Say(ask.question, Type.row.strong)
            ask.approval?.let { Approves(it, brief = true) }
        }
        if (ask.options.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            ask.options.forEachIndexed { i, o ->
                Chip(o.label, strong = o.recommended, enabled = !busy) { if (ask.simple) answers.give(ask, listOf(i)) else open(i) }
            }
            if (ask.always != null) Chip(S.Ask.always, enabled = !busy) { if (ask.simple) answers.give(ask, emptyList(), always = true) else open(ask.always) }
        }
        answers.failed[ask.key]?.let { Say(it, Type.sub.ink(Tint.attention)) }
    }
}

@Composable
fun Field(value: String, onChange: (String) -> Unit, hint: String, modifier: Modifier = Modifier, style: TextStyle = Type.row, lines: Int = 5, fill: androidx.compose.ui.graphics.Color = Tint.raised, trailing: @Composable () -> Unit = {}) {
    Row(modifier.fillMaxWidth().heightIn(min = 52.dp).clip(Shape.control).background(fill).padding(start = 16.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.weight(1f).padding(vertical = 12.dp)) {
            if (value.isEmpty()) Say(hint, style.dim, lines = 1)
            BasicTextField(value, onChange, Modifier.fillMaxWidth().semantics { contentDescription = hint }, textStyle = style, cursorBrush = SolidColor(Tint.listening), maxLines = lines)
        }
        trailing()
    }
}

@Composable
fun ColumnScope.AskSheet(ask: Ask, first: Int?, close: () -> Unit) {
    val answers = LocalDiablo.current.answers
    var picked by remember(ask.key) { mutableStateOf(listOfNotNull(first)) }
    var words by remember(ask.key) { mutableStateOf("") }
    val busy = answers.busy[ask.key] == true
    val give = { always: Boolean -> answers.give(ask, picked, words, always) { took -> if (took) close() } }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Say(ask.kind, Type.sub.strong.ink(Tint.attention))
        Say(ask.question, Type.title)
    }
    ask.approval?.let { Approves(it, brief = false) }
    if (ask.options.isNotEmpty()) Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        ask.options.forEachIndexed { i, o ->
            val on = i in picked
            Row(
                Modifier.fillMaxWidth().clip(Shape.control).background(if (on) Tint.press else Tint.raised).clickable(role = if (ask.multi) Role.Checkbox else Role.RadioButton) { picked = toggle(picked, i, ask.multi) }.padding(16.dp),
                horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically,
            ) {
                val round = if (ask.multi) RoundedCornerShape(6.dp) else CircleShape
                Box(Modifier.size(22.dp).border(1.8.dp, if (on) Tint.attention else Tint.dim, round).background(if (on) Tint.attention else androidx.compose.ui.graphics.Color.Transparent, round), contentAlignment = Alignment.Center) {
                    if (on) Icon(Glyph.CHECK, tint = Tint.attentionInk, size = 15.dp, weight = 3f)
                }
                Column(Modifier.weight(1f)) {
                    Say(o.label, Type.row.strong)
                    if (o.description.isNotEmpty()) Say(o.description, Type.sub.quiet)
                }
            }
        }
    }
    if (ask.words) Field(words, { words = it }, S.Ask.own)
    answers.failed[ask.key]?.let { Text(it, style = Type.sub.ink(Tint.attention)) }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        if (ask.always != null) BigButton(ask.approval?.alwaysLabel?.ifEmpty { null } ?: S.Ask.always, Modifier.weight(1f), enabled = !busy, fill = Tint.press, ink = Tint.text) { give(true) }
        BigButton(S.send, Modifier.weight(1f), enabled = !busy && ready(ask, picked, words), fill = Tint.attention, ink = Tint.attentionInk) { give(false) }
    }
}
