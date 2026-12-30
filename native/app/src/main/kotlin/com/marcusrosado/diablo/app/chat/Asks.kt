package com.marcusrosado.diablo.app.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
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
        if (ask.options.isNotEmpty()) Flow {
            ask.options.forEachIndexed { i, o ->
                Chip(o.label, strong = o.recommended, enabled = !busy) { if (ask.simple) answers.give(ask, listOf(i)) else open(i) }
            }
            if (ask.always != null) Chip(S.Ask.always, enabled = !busy) { if (ask.simple) answers.give(ask, emptyList(), always = true) else open(ask.always) }
        }
        Fault(answers.failed[ask.key])
    }
}

@Composable
fun AskCard(ask: Ask, kind: Boolean = true, after: @Composable ColumnScope.() -> Unit = {}) = Asking(Tint.attention) {
    AskRow(ask, Modifier.fillMaxWidth(), kind)
    after()
}

@Composable
fun ColumnScope.AskSheet(ask: Ask, first: Int?, close: () -> Unit) {
    val answers = LocalDiablo.current.answers
    var picked by remember(ask.key) { mutableStateOf(listOfNotNull(first)) }
    var words by remember(ask.key) { mutableStateOf("") }
    val busy = answers.busy[ask.key] == true
    val give = { always: Boolean -> answers.give(ask, picked, words, always) { took -> if (took) close() } }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Say(ask.kind, Type.small.strong.ink(Tint.attention))
        Say(ask.question, Type.title)
    }
    ask.approval?.let { Approves(it, brief = false) }
    Entries(ask.options.mapIndexed { i, o -> Entry(o.label, o.description, on = i in picked, many = ask.multi) { picked = toggle(picked, i, ask.multi) } })
    if (ask.words) Field(words, { words = it }, S.Ask.own)
    Fault(answers.failed[ask.key])
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        if (ask.always != null) BigButton(ask.approval?.alwaysLabel?.ifEmpty { null } ?: S.Ask.always, Modifier.weight(1f), enabled = !busy, quiet = true) { give(true) }
        BigButton(S.send, Modifier.weight(1f), enabled = !busy && ready(ask, picked, words), fill = Tint.attention, ink = Tint.attentionInk) { give(false) }
    }
}
