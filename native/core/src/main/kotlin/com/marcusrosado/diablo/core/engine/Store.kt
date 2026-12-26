package com.marcusrosado.diablo.core.engine

import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.hub.ChatReply
import com.marcusrosado.diablo.core.hub.Message
import com.marcusrosado.diablo.core.hub.Need
import com.marcusrosado.diablo.core.hub.Question
import com.marcusrosado.diablo.core.hub.ReplyLink
import com.marcusrosado.diablo.core.hub.Section
import com.marcusrosado.diablo.core.hub.Task
import com.marcusrosado.diablo.core.json
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.whole
import java.util.TreeMap
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.encodeToJsonElement

@Serializable
data class Device(val id: Long, val name: String, val hub: String)

@Serializable
enum class LineState { QUEUED, GIVEN, FAILED }

@Serializable
data class Outgoing(
    val clientId: String,
    val section: String,
    val text: String,
    val created: Double,
    val state: LineState = LineState.QUEUED,
    val error: String? = null,
    val files: List<Attached> = emptyList(),
    val where: List<String> = emptyList(),
    val reply: ReplyLink? = null,
    val agent: String? = null,
)

@Serializable
data class Answered(val key: String, val clientId: String)

@Serializable
private data class Meta(
    val device: Device? = null,
    val hubs: List<String> = emptyList(),
    val cursors: Map<String, Long> = emptyMap(),
    val answered: List<Answered> = emptyList(),
    val links: List<String> = emptyList(),
    val marks: Map<String, Mark> = emptyMap(),
)

@Serializable
private data class Den(val questions: List<JsonObject> = emptyList(), val tasks: List<JsonObject> = emptyList(), val needs: List<JsonObject>? = null)

class Fresh(val id: Long, val sent: Boolean)

class Store(private val disk: Disk) {
    private var meta: Meta = read("meta", Meta.serializer()) ?: Meta()
    var sections: List<Section> = read("sections", ListSerializer(Section.serializer())).orEmpty()
        private set
    private var lines: List<Outgoing> = read("outbox", ListSerializer(Outgoing.serializer())).orEmpty()
    private var den: Den = read("den", Den.serializer()) ?: Den()
    var questions: List<Question> = den.questions.map(::Question)
        set(value) {
            field = value
            dirty += "den"
        }
    var tasks: List<Task> = den.tasks.map(::Task)
        set(value) {
            field = value
            dirty += "den"
        }
    var needs: List<Need>? = den.needs?.map(::Need)
        set(value) {
            field = value
            dirty += "den"
        }
    private val bySection = HashMap<String, TreeMap<Long, Message>>()
    private val fresh = HashMap<String, MutableList<Fresh>>()
    private val dirty = LinkedHashSet<String>()

    init {
        for (id in (sections.map { it.id } + lines.map { it.section }).distinct()) {
            val list = read("messages-$id", ListSerializer(Message.serializer())) ?: continue
            bySection[id] = TreeMap(list.associateBy { it.id })
        }
    }

    private fun <T> read(key: String, how: kotlinx.serialization.KSerializer<T>): T? =
        disk.read(key)?.let { runCatching { json.decodeFromString(how, it) }.getOrNull() }

    val device: Device? get() = meta.device
    val hubs: List<String> get() = meta.hubs
    val answered: List<Answered> get() = meta.answered
    val marks: Map<String, Mark> get() = meta.marks
    val outbox: List<Outgoing> get() = lines.filter { it.state != LineState.GIVEN }
    val handed: List<Outgoing> get() = lines.filter { it.state == LineState.GIVEN }

    private fun change(how: (Meta) -> Meta) {
        meta = how(meta)
        dirty += "meta"
    }

    fun setDevice(device: Device?) = change { it.copy(device = device) }
    fun setHubs(list: List<String>) = change { it.copy(hubs = list) }
    fun triedLink(key: String) = key in meta.links
    fun addTriedLink(key: String) = change { it.copy(links = (it.links - key + key).takeLast(LINKS_KEPT)) }
    fun addAnswered(key: String, clientId: String) = change { m -> m.copy(answered = (m.answered.filter { it.key != key } + Answered(key, clientId)).takeLast(ANSWERED_KEPT)) }
    fun dropAnswered(clientId: String) = change { m -> m.copy(answered = m.answered.filter { it.clientId != clientId }) }
    fun cursor(section: String): Long? = meta.cursors[section]
    fun setCursor(section: String, id: Long) {
        if (id > (meta.cursors[section] ?: 0)) change { it.copy(cursors = it.cursors + (section to id)) }
    }

    fun setMark(section: String, mark: Mark) = change { it.copy(marks = it.marks + (section to mark)) }

    fun setSections(list: List<Section>) {
        sections = list.sortedBy { it.position }
        dirty += "sections"
    }

    fun messages(section: String): List<Message> = bySection[section]?.values?.toList().orEmpty()
    fun message(section: String, id: Long): Message? = bySection[section]?.get(id)
    fun oldest(section: String): Long? = bySection[section]?.firstEntry()?.key
    fun newest(section: String): Long = bySection[section]?.lastEntry()?.key ?: 0

    fun addMessages(section: String, list: List<Message>) {
        if (list.isEmpty()) return
        val held = bySection.getOrPut(section) { TreeMap() }
        val taken = HashSet<String>()
        val news = fresh.getOrPut(section) { mutableListOf() }
        for (m in list) {
            val client = m.clientId
            if (m.id !in held) news += Fresh(m.id, m.role == "user" && lines.any { it.clientId == client })
            if (held[m.id] != m) {
                held[m.id] = m
                dirty += "messages-$section"
            }
            withdraw(section, held, m)
            if (m.role == "user" && client != null) taken += client
        }
        if (lines.any { it.state != LineState.GIVEN && it.clientId in taken }) {
            lines = lines.map { if (it.clientId in taken) it.copy(state = LineState.GIVEN, error = null) else it }
            dirty += "outbox"
        }
    }

    private fun withdraw(section: String, held: TreeMap<Long, Message>, m: Message) {
        val edits = m.meta?.get("edits").whole ?: 0
        val again = m.meta?.get("regenerates").whole ?: 0
        val gone = (if (edits > 0) held.subMap(edits, m.id).keys.toList() else emptyList()) + listOf(again).filter { it > 0 }
        for (id in gone) {
            val old = held[id] ?: continue
            if (old.superseded) continue
            held[id] = old.copy(meta = JsonObject(old.meta.orEmpty() + jsonOf("superseded_by" to m.id)))
            dirty += "messages-$section"
        }
    }

    fun takeFresh(section: String): List<Fresh> = fresh.remove(section).orEmpty()

    fun patchQuestion(question: Question) {
        for ((section, held) in bySection) {
            for (m in held.values.toList()) {
                if (m.objects.none { it.text("kind") == "question" && it.text("id") == question.id }) continue
                val next = m.objects.map { if (it.text("kind") == "question" && it.text("id") == question.id) JsonObject(it + question.raw + jsonOf("kind" to "question")) else it }
                held[m.id] = m.copy(meta = JsonObject(m.meta.orEmpty() + ("objects" to JsonArray(next))))
                dirty += "messages-$section"
            }
        }
    }

    fun line(clientId: String): Outgoing? = outbox.firstOrNull { it.clientId == clientId }

    fun queue(line: Outgoing) {
        lines = lines + line
        writeOutbox()
    }

    fun setLine(clientId: String, how: (Outgoing) -> Outgoing) {
        lines = lines.map { if (it.clientId == clientId) how(it) else it }
        writeOutbox()
    }

    fun markFailed(line: Outgoing, error: String) {
        val failed = line.copy(state = LineState.FAILED, error = error)
        lines = if (lines.any { it.clientId == line.clientId }) lines.map { if (it.clientId == line.clientId) failed else it } else lines + failed
        bySection[line.section]?.let { held ->
            held.values.filter { it.role == "user" && it.clientId == line.clientId }.map { it.id }.forEach {
                held.remove(it)
                dirty += "messages-${line.section}"
            }
        }
        writeOutbox()
    }

    fun drop(clientId: String) {
        lines = lines.filter { it.clientId != clientId }
        writeOutbox()
    }

    private fun writeOutbox() {
        dirty -= "outbox"
        disk.write("outbox", json.encodeToString(ListSerializer(Outgoing.serializer()), lines))
    }

    fun forgetHub() {
        (bySection.keys + sections.map { it.id }).forEach { disk.remove("messages-$it") }
        bySection.clear()
        fresh.clear()
        change { it.copy(cursors = emptyMap(), marks = emptyMap()) }
        questions = emptyList()
        tasks = emptyList()
        needs = null
        sections = emptyList()
        lines = outbox
        dirty.removeAll { it.startsWith("messages-") }
        dirty += listOf("sections", "outbox")
    }

    fun forgetAll() {
        forgetHub()
        lines = emptyList()
        change { Meta(hubs = it.hubs, links = it.links) }
    }

    fun save() {
        val going = dirty.toList()
        dirty.clear()
        for (key in going) {
            val said = when {
                key == "meta" -> json.encodeToString(Meta.serializer(), meta)
                key == "sections" -> json.encodeToString(ListSerializer(Section.serializer()), sections)
                key == "outbox" -> json.encodeToString(ListSerializer(Outgoing.serializer()), lines)
                key == "den" -> json.encodeToString(Den.serializer(), Den(questions.map { it.raw }, tasks.map { it.raw }, needs?.map { it.raw }))
                else -> json.encodeToString(ListSerializer(Message.serializer()), messages(key.removePrefix("messages-")).takeLast(KEEP))
            }
            disk.write(key, said)
        }
    }

    companion object {
        const val KEEP = 500
        private const val ANSWERED_KEPT = 50
        private const val LINKS_KEPT = 20
    }
}

fun turnMessages(line: Outgoing, reply: ChatReply, now: Double): List<Message> {
    val meta = jsonOf("section" to line.section, "client_id" to line.clientId)
    val mine = JsonObject(
        meta + listOfNotNull(
            line.files.ifEmpty { null }?.let { "attachments" to json.encodeToJsonElement(ListSerializer(Attached.serializer()), it.map { f -> f.copy(local = null) }) },
            line.reply?.let { "reply_to" to json.encodeToJsonElement(ReplyLink.serializer(), it) },
        ),
    )
    return listOfNotNull(
        if (reply.userId > 0) Message(reply.userId, "user", text = line.text, ts = line.created, meta = mine) else null,
        if (reply.id > 0) Message(reply.id, "assistant", text = reply.reply, ts = now, persona = reply.persona, meta = JsonObject(meta + jsonOf("objects" to reply.objects))) else null,
    )
}
