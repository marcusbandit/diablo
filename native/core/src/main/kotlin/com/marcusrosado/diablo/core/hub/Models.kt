package com.marcusrosado.diablo.core.hub

import com.marcusrosado.diablo.core.flag
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import com.marcusrosado.diablo.core.words
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

const val MAIN = "diablo"
const val NO_WORDS = "What do you make of this?"

@Serializable
data class Section(
    val id: String,
    val name: String = "",
    val position: Double = 0.0,
    val hidden: Boolean = false,
    val deleted: Boolean = false,
) {
    val visible: Boolean get() = !deleted && (!hidden || id == MAIN)
}

@Serializable
data class Attached(
    val id: String = "",
    val name: String = "",
    val size: Long = 0,
    @SerialName("media_type") val mediaType: String = "",
    val local: String? = null,
)

@Serializable
data class ReplyLink(
    val id: Long,
    val speaker: String = "diablo",
    val ts: Double? = null,
    val source: String = "",
    val excerpt: String = "",
    val section: String? = null,
)

@Serializable
data class Message(
    val id: Long,
    val role: String,
    val source: String? = null,
    val text: String = "",
    val ts: Double = 0.0,
    val meta: JsonObject? = null,
    val persona: String? = null,
) {
    val clientId: String? get() = meta?.get("client_id")?.words?.ifEmpty { null }
    val superseded: Boolean get() = meta?.get("superseded_by").whole != null
    val speaker: String? get() = persona?.ifEmpty { null } ?: meta?.text("persona")?.ifEmpty { null }
    val objects: List<JsonObject> get() = meta?.objects("objects").orEmpty()
}

data class Option(val label: String, val description: String = "", val recommended: Boolean = false, val dismiss: Boolean = false)

data class Approval(val fields: List<Pair<String, String>>, val body: String, val approve: Int?, val always: Boolean, val alwaysLabel: String)

data class Question(val raw: JsonObject) {
    val id: String = raw.text("id")
    val header: String = raw.text("header")
    val question: String = raw.text("question")
    val options: List<Option> = raw.objects("options").map { Option(it.text("label"), it.text("description")) }
    val recommended: Int? = raw.whole("recommended")?.toInt()?.takeIf { it in options.indices }
    val multi: Boolean = raw.flag("multi")
    val allowText: Boolean = raw.flag("allow_text")
    val state: String = raw.text("state").ifEmpty { "pending" }
    val created: Double = raw.number("created") ?: 0.0
    val section: String? = raw["section"].text
    val conv: String = raw["conv"].words
    val quiet: Set<Int> = raw["quiet"].let { (it as? kotlinx.serialization.json.JsonArray).orEmpty() }.mapNotNull { it.whole?.toInt() }.toSet()
    val guarded: Boolean = raw.flag("paired") || raw.flag("exact")
    val answer: JsonObject? = raw.obj("answer")
    val approval: Approval? = raw.obj("approval")?.let { a ->
        Approval(a.objects("fields").map { it.text("label") to it["value"].words }, a.text("body"), a.whole("approve")?.toInt(), a.flag("always"), a.text("always_label"))
    }

    val pending: Boolean get() = state == "pending"
    val answerable: Boolean get() = pending && !conv.startsWith("web-")
}

data class TaskAsk(val id: String, val question: String, val options: List<Option>, val multi: Boolean)

data class Task(val raw: JsonObject) {
    val id: String = raw.text("id")
    val title: String = raw.text("title")
    val state: String = raw.text("state")
    val step: String = raw.text("step")
    val source: String = raw.text("source")
    val startedAt: Double? = raw.number("started_at")
    val finishedAt: Double? = raw.number("finished_at")
    val updatedAt: Double? = raw.number("updated_at")
    val seenAt: Double? = raw.number("seen_at")
    val ask: TaskAsk? = raw.obj("ask")?.let { a ->
        TaskAsk(a["id"].words, a.text("question"), a.objects("options").map { Option(it.text("label"), it.text("description"), it.flag("recommended"), it.flag("dismiss")) }, a.flag("multi"))
    }
}

data class Need(val raw: JsonObject) {
    val id: String = raw["id"].words
    val question: Boolean = raw.text("kind") == "question"
    val title: String = raw.text("title")
    val words: String = raw.text("text")
    val since: Double = raw.number("since") ?: 0.0
    val asked: Question? = raw.obj("question")?.let(::Question)
}

data class BusyTurn(val conv: String, val since: Double, val words: String, val step: String) {
    companion object {
        fun from(o: JsonObject) = BusyTurn(o.text("conv"), o.number("since") ?: 0.0, o.text("words"), o.text("step"))
    }
}

data class Reminder(val id: String, val text: String, val due: String?, val kind: String = "", val repeats: String = "") {
    companion object {
        fun from(o: JsonObject) = Reminder(o["id"].words, o.text("text"), o["next_due_utc"].text, o.text("kind"), o.text("repeats"))
    }
}

data class TurnStep(val step: String, val tool: String) {
    companion object {
        fun from(e: JsonElement): TurnStep? = e.obj?.let { TurnStep(it.text("step"), it.text("tool")) } ?: e.text?.let { TurnStep(it, "") }
    }
}

data class TurnNote(val after: Int, val text: String) {
    companion object {
        fun from(o: JsonObject) = TurnNote(o.whole("after")?.toInt() ?: 0, o.text("text"))
    }
}

data class LiveTurn(
    val turn: String,
    val section: String,
    val clientId: String?,
    val message: Long?,
    val persona: String?,
    val since: Double,
    val state: String,
    val n: Int,
    val steps: List<TurnStep>,
    val notes: List<TurnNote>,
    val text: String,
) {
    companion object {
        fun from(o: JsonObject) = LiveTurn(
            o["turn"].words, o.text("section"), o["client_id"].words.ifEmpty { null }, o.whole("message"), o["persona"].text,
            o.number("since") ?: 0.0, o.text("state"), o.whole("n")?.toInt() ?: 0,
            (o["steps"] as? kotlinx.serialization.json.JsonArray).orEmpty().mapNotNull(TurnStep::from), o.objects("notes").map(TurnNote::from), o.text("text"),
        )
    }
}

data class ChatReply(val reply: String, val id: Long, val userId: Long, val objects: List<JsonObject>, val persona: String?) {
    companion object {
        fun from(o: JsonObject) = ChatReply(o.text("reply"), o.whole("id") ?: 0, o.whole("user_id") ?: 0, o.objects("objects"), o["persona"].text)
    }
}

data class Paired(val token: String, val deviceId: Long, val deviceName: String, val hubs: List<String>)

data class ActResult(val message: String, val panel: List<JsonObject>?, val chat: ChatLine? = null)

data class ChatLine(val text: String, val agent: String?, val where: List<String>) {
    companion object {
        fun from(o: JsonObject) = o.text("text").takeIf { it.isNotBlank() && !o.flag("sent") }?.let { ChatLine(it, o.text("agent").ifEmpty { null }, o.texts("where")) }
    }
}
