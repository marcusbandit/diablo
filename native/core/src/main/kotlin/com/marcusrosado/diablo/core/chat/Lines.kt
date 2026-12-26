package com.marcusrosado.diablo.core.chat

import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.EngineState
import com.marcusrosado.diablo.core.engine.Link
import com.marcusrosado.diablo.core.engine.Shown
import com.marcusrosado.diablo.core.engine.ShownState
import com.marcusrosado.diablo.core.engine.Turn
import com.marcusrosado.diablo.core.hub.BusyTurn
import com.marcusrosado.diablo.core.hub.NO_WORDS
import com.marcusrosado.diablo.core.hub.ReplyLink
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.whole
import java.time.LocalDate
import kotlin.math.abs
import kotlinx.serialization.json.JsonObject

const val GROUP_S = 7 * 60
private const val EXCERPT = 160

enum class Sender { YOU, DIABLO, MILIM, SYSTEM }

data class Row(val sender: Sender, val head: Boolean, val last: Boolean, val day: Double?, val unread: Boolean)

private fun known(persona: String?): Sender? = when (persona) {
    "milim" -> Sender.MILIM
    "diablo" -> Sender.DIABLO
    else -> null
}

fun arrange(lines: List<Shown>, unread: Int? = null): List<Row> {
    val rows = ArrayList<Row>(lines.size)
    var start = -1
    var day = LocalDate.MIN
    for ((i, line) in lines.withIndex()) {
        val sender = when (line.role) {
            "user" -> Sender.YOU
            "assistant" -> known(line.persona) ?: Sender.DIABLO
            else -> Sender.SYSTEM
        }
        val on = if (line.ts > 0) dayOf(line.ts) else null
        val fresh = on != null && on > day
        if (fresh) day = on!!
        val marked = i == unread
        val opens = start < 0 || fresh || marked || breaks(lines[start], rows[start].sender, line, sender)
        if (opens) {
            if (i > 0) rows[i - 1] = rows[i - 1].copy(last = true)
            start = i
        }
        rows += Row(sender, opens && sender != Sender.SYSTEM, i == lines.lastIndex, if (fresh) line.ts else null, marked)
    }
    return rows
}

private fun breaks(start: Shown, from: Sender, line: Shown, to: Sender): Boolean = when {
    linkOf(line.meta) != null -> true
    from != to -> true
    to == Sender.SYSTEM -> false
    start.ts <= 0 || line.ts <= 0 -> false
    else -> dayOf(start.ts) != dayOf(line.ts) || abs(line.ts - start.ts) >= GROUP_S
}

fun firstUnread(lines: List<Shown>, mark: Long?): Int? {
    if (mark == null) return null
    return lines.indexOfFirst { it.role == "assistant" && it.id != null && it.id >= mark }.takeIf { it >= 0 }
}

private fun flat(text: String) = text.replace(Regex("\\s+"), " ").trim()
private fun cut(text: String) = if (text.length <= EXCERPT) text else text.take(EXCERPT - 3).trimEnd() + "..."

fun excerptOf(line: Shown): String {
    val files = line.files
    if (files.isNotEmpty() && (line.text.isBlank() || line.text == NO_WORDS)) return cut(Words.attached(files.joinToString(", ") { it.name }))
    return cut(flat(plain(line.text))).ifEmpty { Words.CARD }
}

fun linkTo(line: Shown): ReplyLink? {
    val id = line.id ?: return null
    if (line.role != "user" && line.role != "assistant") return null
    val speaker = if (line.role == "user") "marcus" else if (line.persona == "milim") "milim" else "diablo"
    return ReplyLink(id, speaker, line.ts, "", excerptOf(line))
}

fun linkOf(meta: JsonObject?): ReplyLink? {
    val r = meta?.obj("reply_to") ?: return null
    val id = r.whole("id") ?: return null
    return ReplyLink(id, r.text("speaker").ifEmpty { "diablo" }, r.number("ts"), r.text("source"), r.text("excerpt").ifBlank { Words.CARD }, r["section"].text)
}

private val SSH_ARGS = setOf("-o", "-i", "-p", "-l", "-F", "-J", "-L", "-R", "-D", "-E", "-b", "-c", "-m", "-S", "-W", "-w")
private val LAUNCH = setOf("t3_thread_launch", "create_threads", "delegate_task", "t3_thread_send")
private val STEPS = mapOf(
    "WebSearch" to "searching the web", "WebFetch" to "reading the web", "Read" to "reading files", "Glob" to "looking through files",
    "Grep" to "searching files", "Write" to "writing files", "Edit" to "editing files", "Task" to "asking a helper", "Agent" to "asking a helper",
    "ToolSearch" to "finding a tool", "hue_light" to "the lights", "lights" to "the lights", "notify" to "messaging you", "save_fact" to "remembering",
    "recall_facts" to "remembering", "forget_fact" to "forgetting", "confirm_fact" to "remembering", "add_reminder" to "setting a reminder",
    "list_reminders" to "checking reminders", "cancel_reminder" to "cancelling a reminder", "update_reminder" to "changing a reminder",
    "watch_t3_thread" to "watching T3", "update_task" to "updating a task", "emit_object" to "making a card", "ask_user" to "asking you",
    "send_voice" to "speaking", "brain_search" to "searching the vault", "brain_read" to "reading the vault", "brain_log" to "writing the vault",
    "Bash" to "running a command", "run_shell" to "running a command",
)

fun stepWords(label: String): String {
    val head = label.substringBefore(": ")
    val detail = label.substringAfter(": ", "").trim()
    val name = head.substringBefore(" on ").trim()
    val host = head.substringAfter(" on ", "")
    return when {
        name.isEmpty() -> ""
        name in LAUNCH -> if (host.isEmpty()) "launching on T3" else "launching on $host"
        name.startsWith("t3_") -> if (host.isEmpty()) "checking T3" else "T3 on $host"
        "mail" in name || "jorbis" in name -> "checking mail"
        (name == "Bash" || name == "run_shell") && detail.startsWith("ssh ") -> sshHost(detail)?.let { "on $it" } ?: STEPS.getValue(name)
        else -> STEPS[name] ?: name.replace('_', ' ')
    }
}

private fun sshHost(detail: String): String? {
    val words = detail.split(Regex("\\s+")).drop(1)
    var k = 0
    while (k < words.size) {
        if (words[k] in SSH_ARGS) k++ else if (!words[k].startsWith("-")) return words[k].substringAfterLast('@')
        k++
    }
    return null
}

private fun cap(text: String) = text.replaceFirstChar { it.uppercaseChar() }

fun turnSince(busy: List<BusyTurn>, turns: Map<String, Turn>, section: String): Double? =
    (busy.filter { it.conv == Engine.convOf(section) }.map { it.since } + listOfNotNull(turns[section]?.since)).minOrNull()

fun liveLine(busy: List<BusyTurn>, turns: Map<String, Turn>, now: Double, section: String? = null): String? {
    var hub = busy.filter { section == null || it.conv == Engine.convOf(section) }.maxByOrNull { it.since }
    var own = if (section != null) turns[section] else turns.values.maxByOrNull { it.since }
    if (section != null && hub == null && own == null) {
        hub = busy.maxByOrNull { it.since }
        own = turns.values.maxByOrNull { it.since }
    }
    val since = hub?.since ?: own?.since ?: return null
    val heard = own?.let { it.tool.ifEmpty { stepWords(it.step) } }.orEmpty()
    val said = hub?.let { h -> if (h.words.isNotEmpty() && h.words != Words.THINKING) h.words else stepWords(h.step) }.orEmpty()
    val what = cap(said.ifEmpty { heard }.ifEmpty { Words.THINKING })
    val took = elapsed(now - since)
    return if (took.isEmpty()) what else what + Words.SEP + took
}

fun receiptFor(lines: List<Shown>, since: Double?): String? {
    if (since == null) return null
    for (l in lines.asReversed()) {
        if (l.role == "assistant" && l.state == ShownState.LIVE) continue
        if (l.role == "assistant") return null
        if (l.role == "user" && l.state == ShownState.SENT) return if (l.ts > since + 0.5) l.key else null
    }
    return null
}

fun stepsLine(meta: JsonObject?): String? {
    val words = meta?.get("steps").list.map { s -> stepWords(s.text ?: s.obj?.let { it.text("step").ifEmpty { it.text("tool") } }.orEmpty()) }
    return words.filter { it.isNotEmpty() }.distinct().ifEmpty { return null }.joinToString(", ").let(::cap)
}

enum class Doing { RESTING, LISTENING, THINKING, SPEAKING, TROUBLE }

fun doing(s: EngineState, typing: Boolean = false): Doing = when {
    s.link == Link.REFUSED -> Doing.TROUBLE
    s.sending || s.working -> Doing.THINKING
    s.speaking -> Doing.SPEAKING
    typing -> Doing.LISTENING
    else -> Doing.RESTING
}
