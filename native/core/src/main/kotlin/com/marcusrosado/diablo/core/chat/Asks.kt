package com.marcusrosado.diablo.core.chat

import com.marcusrosado.diablo.core.engine.EngineState
import com.marcusrosado.diablo.core.flag
import com.marcusrosado.diablo.core.hub.Approval
import com.marcusrosado.diablo.core.hub.MAIN
import com.marcusrosado.diablo.core.hub.Need
import com.marcusrosado.diablo.core.hub.Option
import com.marcusrosado.diablo.core.hub.Question
import com.marcusrosado.diablo.core.hub.Task
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole

data class Ask(
    val key: String,
    val kind: String,
    val question: String,
    val options: List<Option>,
    val multi: Boolean,
    val words: Boolean,
    val section: String,
    val created: Double,
    val approval: Approval? = null,
    val always: Int? = null,
    val from: Question? = null,
    val card: String? = null,
    val cardTitle: String? = null,
) {
    val recommended: Int? get() = options.indexOfFirst { it.recommended }.takeIf { it >= 0 }

    val simple: Boolean
        get() = !(from?.guarded == true && !brief(approval)) && !multi && options.size in 1..4 && options.all { it.label.length <= 28 }
}

private val PLAIN = Regex("^[ -~]*$")

private fun brief(a: Approval?): Boolean = a == null || (a.body.isEmpty() && a.fields.all { (label, value) -> label.length <= 10 && value.length <= 32 && PLAIN.matches(label + value) })

fun asked(q: Question): Ask {
    val kind = if (q.header == Words.MAIL || q.conv.startsWith("mail-approval")) Words.MAIL else q.header.ifEmpty { Words.QUESTION }
    val yes = q.approval?.takeIf { it.always && !q.multi }?.let { it.approve ?: 0 }?.takeIf { it in q.options.indices }
    return Ask(
        "q:${q.id}", kind, q.question, q.options.mapIndexed { i, o -> o.copy(recommended = i == q.recommended) }, q.multi, q.allowText,
        q.section ?: MAIN, q.created, q.approval, yes, from = q,
    )
}

fun asked(t: Task): Ask? {
    val a = t.ask ?: return null
    if (t.state != "waiting" || a.question.isEmpty()) return null
    return Ask("t:${t.id}:${a.id.ifEmpty { a.question }}", t.title, a.question, a.options, a.multi, true, MAIN, t.updatedAt ?: t.startedAt ?: 0.0, card = t.id, cardTitle = t.title)
}

private fun bare(need: Need, task: Task?): Ask {
    val title = task?.title ?: need.title
    val own = task?.source?.startsWith("t3:") != true
    return Ask(
        "t:${need.id}:bare:${need.since}", title, need.words.ifEmpty { task?.step.orEmpty().ifEmpty { title } },
        if (own) listOf(Option(Words.LET_GO, dismiss = true)) else emptyList(), false, true, MAIN, need.since, card = need.id, cardTitle = title,
    )
}

fun collect(needs: List<Need>?, questions: List<Question>, tasks: List<Task>, answered: Set<String>): List<Ask> {
    val all = if (needs == null) questions.map(::asked) + tasks.mapNotNull(::asked) else needs.mapNotNull { need ->
        if (need.question) (questions.firstOrNull { it.id == need.id } ?: need.asked)?.let(::asked)
        else tasks.firstOrNull { it.id == need.id }.let { task -> task?.let(::asked) ?: bare(need, task) }
    }
    return all.filter { it.key !in answered }.sortedByDescending { it.created }
}

fun collect(s: EngineState): List<Ask> = collect(s.needs, s.questions, s.tasks, s.answered)

fun toggle(picked: List<Int>, index: Int, multi: Boolean): List<Int> = when {
    !multi -> if (picked == listOf(index)) emptyList() else listOf(index)
    index in picked -> picked - index
    else -> (picked + index).sorted()
}

fun ready(ask: Ask, picked: List<Int>, words: String): Boolean = picked.isNotEmpty() || (ask.words && words.isNotBlank())

fun answerText(ask: Ask, picked: List<Int>, words: String): String =
    listOf(picked.mapNotNull { ask.options.getOrNull(it)?.label }.joinToString(", "), words.trim()).filter { it.isNotEmpty() }.joinToString(". ")

fun taskLine(ask: Ask, picked: List<Int>, words: String): String = Words.forTask(ask.cardTitle ?: ask.kind, answerText(ask, picked, words))

fun settledLine(q: Question): String = when (q.state) {
    "answered" -> {
        val a = q.answer
        val because = a?.text("because").orEmpty()
        if (a?.text("source") == "always" && because.isNotEmpty()) because else {
            val labels = a?.texts("labels").orEmpty().ifEmpty { a?.get("choices").list.mapNotNull { c -> c.whole?.let { q.options.getOrNull(it.toInt())?.label } } }.joinToString(", ")
            val said = listOf(if (a?.flag("always") == true) Words.withAlways(labels) else labels, a?.text("text").orEmpty().trim()).filter { it.isNotEmpty() }.joinToString(". ")
            if (said.isEmpty()) Words.ANSWERED else Words.picked(said)
        }
    }
    "expired" -> Words.EXPIRED
    "superseded" -> Words.SUPERSEDED
    else -> Words.CANCELLED
}
