package com.marcusrosado.diablo.core.engine

import com.marcusrosado.diablo.core.hub.ActResult
import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.hub.BusyTurn
import com.marcusrosado.diablo.core.hub.ChatReply
import com.marcusrosado.diablo.core.hub.Hub
import com.marcusrosado.diablo.core.hub.HubError
import com.marcusrosado.diablo.core.hub.MAIN
import com.marcusrosado.diablo.core.hub.Message
import com.marcusrosado.diablo.core.hub.Need
import com.marcusrosado.diablo.core.hub.Question
import com.marcusrosado.diablo.core.hub.ReplyLink
import com.marcusrosado.diablo.core.hub.Section
import com.marcusrosado.diablo.core.hub.Task
import com.marcusrosado.diablo.core.json
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.parseJson
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import com.marcusrosado.diablo.core.words
import com.marcusrosado.diablo.wire.HubProof
import java.io.File
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.min
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.encodeToJsonElement
import okhttp3.OkHttpClient

enum class Link { STARTING, ONLINE, OFFLINE, UNPAIRED, REFUSED }

enum class ShownState { SENT, SENDING, QUEUED, FAILED, LIVE }

data class Turn(val state: String, val step: String, val tool: String, val since: Double)

data class Shown(
    val key: String,
    val id: Long?,
    val role: String,
    val text: String,
    val ts: Double,
    val meta: JsonObject? = null,
    val persona: String? = null,
    val state: ShownState = ShownState.SENT,
    val clientId: String? = null,
    val error: String? = null,
    val held: Boolean = false,
    val live: LiveReply? = null,
) {
    val files: List<Attached> get() = meta?.get("attachments")?.let { runCatching { json.decodeFromJsonElement(ListSerializer(Attached.serializer()), it) }.getOrNull() }.orEmpty()
    val objects: List<JsonObject> get() = meta?.objects("objects").orEmpty()
}

data class LiveWords(val id: String, val text: String, val section: String, val since: Double, val persona: String?)

enum class PairingFault { NOT_A_CODE, NO_HUB, SILENT, UNKNOWN_CODE, TOO_MANY, REFUSED }

data class PairingState(val working: Boolean = false, val fault: PairingFault? = null, val confirm: Pairing? = null)

data class EngineState(
    val ready: Boolean = false,
    val link: Link = Link.STARTING,
    val hub: String? = null,
    val device: Device? = null,
    val sections: List<Section> = emptyList(),
    val lines: Map<String, List<Shown>> = emptyMap(),
    val unread: Map<String, Long?> = emptyMap(),
    val questions: List<Question> = emptyList(),
    val tasks: List<Task> = emptyList(),
    val needs: List<Need>? = null,
    val answered: Set<String> = emptySet(),
    val busy: List<BusyTurn> = emptyList(),
    val turns: Map<String, Turn> = emptyMap(),
    val sending: Boolean = false,
    val speaking: Boolean = false,
    val pairing: PairingState = PairingState(),
    val panels: Map<String, Int> = emptyMap(),
    val practice: Int = 0,
    val practiceLive: LiveWords? = null,
    val wipes: Int = 0,
) {
    val working: Boolean get() = busy.isNotEmpty() || turns.isNotEmpty()
}

interface ReadAloud {
    val on: Boolean
    fun waiting(on: Boolean)
    fun say(id: Long, text: String, persona: String?, asked: Double)

    object Silent : ReadAloud {
        override val on = false
        override fun waiting(on: Boolean) = Unit
        override fun say(id: Long, text: String, persona: String?, asked: Double) = Unit
    }
}

class EngineOptions(
    val disk: Disk,
    val secrets: Secrets,
    val deviceName: String,
    val files: File,
    val client: OkHttpClient = Hub.shared.newBuilder().addNetworkInterceptor(HubProof(File(files, "hub-proof"))).build(),
    val aloud: ReadAloud = ReadAloud.Silent,
    val linked: (hubs: List<String>, token: String?) -> Unit = { _, _ -> },
    val later: (Boolean) -> Unit = {},
    val notSent: String = "Not sent",
    val fileGone: String = "File no longer on phone",
    val pollMs: Long = 60_000,
    val retryMs: Long = 15_000,
    val streamRetryMs: Long = 1_500,
    val pingS: Int = 15,
    val speakMs: Long = 2_600,
    val handoverMs: Long = 20_000,
    val leaveMs: Long = 600,
    val shareMs: Long = 700,
    val dispatcher: CoroutineDispatcher = Dispatchers.Default.limitedParallelism(1),
)

sealed interface Said<out T> {
    data class Ok<T>(val value: T) : Said<T>
    data class No(val status: Int, val why: String) : Said<Nothing>
}

enum class Verdict { TAKEN, WAIT, FAIL, UNPAIRED }

fun verdict(status: Int, detail: String = ""): Verdict = when {
    status == 502 && detail.startsWith("the agent failed") -> Verdict.FAIL
    status in setOf(0, 409, 429, 502, 503, 504) -> Verdict.WAIT
    status == 401 || status == 403 -> Verdict.UNPAIRED
    else -> Verdict.FAIL
}

class Engine(private val o: EngineOptions) {
    private class Post(var line: Outgoing) {
        val taken = CompletableDeferred<Verdict>()
        var job: Job? = null
    }

    private class Look(val section: String, val seeing: Boolean, val atEnd: Boolean)

    private val scope = CoroutineScope(SupervisorJob() + o.dispatcher)
    private val flow = MutableStateFlow(EngineState())
    val state: StateFlow<EngineState> = flow.asStateFlow()

    private lateinit var store: Store
    private val opened = CompletableDeferred<Unit>()
    private var token: String? = null
    private var hub: Hub? = null
    private var hubsFrom: String? = null
    private var foreground = false
    private var pairings = 0

    private var round: Job? = null
    private var syncing = false
    private var again = false
    private var stream: Job? = null
    private var streamBase: String? = null
    private var reading: Job? = null
    private var flushing: Job? = null
    private var flushLater: Job? = null
    private var flushTries = 0
    private var saving: Job? = null
    private var sharing: Job? = null
    private var talking: Job? = null

    private val posts = LinkedHashMap<String, Post>()
    private val written = LiveReplies()
    private val replyKeys = HashMap<Long, String>()
    private val newestAt = HashMap<String, Long>()
    private val handovers = HashMap<String, Job>()
    private val mine = HashSet<String>()
    private val spoken = LinkedHashMap<String, Pair<LiveWords, Job>>()
    private val rows = HashMap<String, Pair<Message, Shown>>()
    private val looks = HashMap<String, Look>()
    private val leaving = HashMap<String, Job>()
    private val dealing = HashSet<String>()
    private var behind = true
    private var reads: Map<String, Long>? = null
    private var awaited = false
    private var answering = 0
    private val kept = ConcurrentHashMap<String, JsonObject>()
    private val copies = File(o.files, "sent")

    private fun now() = System.currentTimeMillis() / 1000.0
    private fun set(how: (EngineState) -> EngineState) = flow.update(how)
    private fun newId() = "${Hub.SOURCE}-${UUID.randomUUID()}"

    fun start() {
        scope.launch {
            if (::store.isInitialized) return@launch
            store = Store(o.disk)
            token = o.secrets.get()
            for ((section, mark) in store.marks) store.setMark(section, hidden(mark))
            set {
                it.copy(
                    ready = true, device = store.device.takeIf { token != null }, sections = store.sections, answered = answeredKeys(),
                    questions = store.questions.filter(Question::answerable), tasks = store.tasks, needs = store.needs,
                )
            }
            showAll()
            o.linked(store.hubs, token)
            opened.complete(Unit)
            kick()
        }
    }

    fun stop() {
        scope.cancel()
    }

    suspend fun flushed() = withContext(o.dispatcher) {
        opened.await()
        store.save()
    }

    fun setForeground(on: Boolean) {
        scope.launch {
            opened.await()
            if (on == foreground) return@launch
            foreground = on
            if (on) {
                behind = true
                looks.values.map { it.section }.distinct().forEach(::see)
                kick()
            } else {
                looks.values.map { it.section }.distinct().forEach { change(it, ::hidden) }
                round?.cancel()
                stopStream()
                store.save()
                o.later(store.outbox.any { it.state == LineState.QUEUED })
            }
        }
    }

    private fun kick() {
        if (!foreground || !opened.isCompleted) return
        again = true
        if (syncing && round?.isActive == true) return
        round?.cancel()
        round = scope.launch {
            while (true) {
                again = false
                syncing = true
                try {
                    sync()
                } finally {
                    syncing = false
                }
                if (!again) delay(if (flow.value.link == Link.ONLINE) o.pollMs else o.retryMs)
            }
        }
    }

    private suspend fun pick(): Hub? {
        val bases = store.hubs.toMutableList()
        var i = 0
        while (i < bases.size) {
            val base = bases[i++]
            val hub = Hub(base, token, o.client)
            try {
                hub.ping()
                return hub
            } catch (e: HubError) {
                if (e.status == 503 && base == store.device?.hub) {
                    val primary = hubUrl(runCatching { hub.primary() }.getOrNull())
                    if (primary != null && primary !in bases) bases += primary
                }
            }
        }
        return null
    }

    private suspend fun sync() {
        if (store.hubs.isEmpty() || token == null) {
            dropInflight()
            hub = null
            stopStream()
            set { it.copy(link = Link.UNPAIRED, hub = null) }
            return
        }
        val before = pairings
        val found = pick()
        if (before != pairings) return
        if (found == null) {
            lose(Link.OFFLINE)
            return
        }
        if (hub?.base != found.base) stopStream()
        hub = found
        try {
            coroutineScope {
                launch { syncSections(found) }
                launch { syncReads(found) }
            }
            flushOutbox()
            listen(found)
            coroutineScope {
                launch { syncDen(found) }
                for (section in store.sections.filter { it.visible }) launch {
                    try {
                        pull(found, section.id)
                    } catch (e: HubError) {
                        if (e.status == 0 || e.status == 401 || e.status == 403) throw e
                    }
                }
            }
            askHanded(found)
            behind = false
            shareSoon()
            set { it.copy(link = Link.ONLINE, hub = found.base, pairing = it.pairing.copy(fault = null)) }
            learnHubs(found)
        } catch (e: HubError) {
            if (before != pairings) return
            if (e.status == 401 || e.status == 403) refuse() else lose(Link.OFFLINE)
        } finally {
            saveSoon()
        }
    }

    private fun lose(link: Link) {
        dropInflight()
        hub = null
        stopStream()
        set { it.copy(link = link, hub = null) }
        settleAloud()
    }

    private fun refuse() {
        dropInflight()
        stopStream()
        store.forgetHub()
        clearShown()
        lose(Link.REFUSED)
        saveSoon()
    }

    private fun clearShown() {
        written.clear()
        rows.clear()
        replyKeys.clear()
        newestAt.clear()
        dealing.clear()
        reads = null
        kept.clear()
        keptKeys().forEach { o.disk.remove(it) }
        o.disk.remove(KEPT)
        set { it.copy(sections = emptyList(), questions = emptyList(), tasks = emptyList(), needs = null, turns = emptyMap(), busy = emptyList(), practiceLive = null, wipes = it.wipes + 1) }
        showAll()
    }

    private suspend fun syncSections(hub: Hub) {
        val list = hub.sections()
        if (list.isEmpty()) return
        store.setSections(list)
        set { it.copy(sections = store.sections) }
    }

    private suspend fun syncReads(hub: Hub) {
        try {
            val marks = hub.readMarks()
            reads = marks
            marks.forEach(::readElsewhere)
        } catch (e: HubError) {
            reads = null
            if (e.status == 0 || e.status == 401 || e.status == 403) throw e
        }
    }

    private suspend fun syncDen(hub: Hub) = coroutineScope {
        var questions: List<Question> = emptyList()
        var tasks: List<Task> = emptyList()
        var busy: List<BusyTurn> = emptyList()
        var needs: List<Need>? = null
        val asking = listOf(launch { questions = hub.questions() }, launch { tasks = hub.tasks() }, launch { busy = hub.busy() }, launch { needs = hub.needs() })
        asking.forEach { it.join() }
        store.questions = questions
        store.tasks = tasks
        store.needs = needs?.filter { it.id !in dealing }
        set { it.copy(questions = questions.filter { q -> q.answerable && q.id !in dealing }, tasks = tasks, busy = busy, needs = store.needs) }
    }

    private suspend fun learnHubs(hub: Hub) {
        if (hubsFrom == hub.base) return
        val before = pairings
        val named = try {
            hubList(hub.namedHubs())
        } catch (_: HubError) {
            return
        }
        if (before != pairings) return
        hubsFrom = hub.base
        val hubs = (named + store.hubs).distinct()
        if (hubs != store.hubs) {
            store.setHubs(hubs)
            o.linked(hubs, token)
        }
    }

    private suspend fun pull(hub: Hub, section: String) {
        val held = store.cursor(section)
        var cursor = held
        var fresh = false
        for (page in 0 until 10) {
            val batch = hub.messages(section, after = cursor)
            if (batch.isEmpty()) break
            if (batch.any { it.role == "assistant" && store.message(section, it.id) == null }) fresh = true
            store.addMessages(section, batch)
            posts.forEach { (id, post) -> if (store.line(id) == null) post.taken.complete(Verdict.TAKEN) }
            cursor = batch.maxOf { it.id }
            store.setCursor(section, cursor)
            if (batch.size < 200) break
        }
        if (section !in store.marks) store.setMark(section, startAt(reads?.get(section) ?: store.newest(section)))
        show(section)
        if (fresh && held != null) speak()
        saveSoon()
    }

    private suspend fun pullQuietly(hub: Hub, section: String) {
        try {
            pull(hub, section)
        } catch (_: HubError) {
        }
    }

    suspend fun older(section: String): Boolean = withContext(o.dispatcher) {
        val hub = hub ?: return@withContext false
        val oldest = store.oldest(section) ?: return@withContext false
        val page = try {
            hub.messages(section, before = oldest)
        } catch (_: HubError) {
            return@withContext true
        }
        store.addMessages(section, page)
        store.takeFresh(section)
        show(section)
        page.isNotEmpty()
    }

    fun send(text: String, section: String = MAIN, files: List<Attached> = emptyList(), where: List<String> = emptyList(), reply: ReplyLink? = null, agent: String? = null, answers: String? = null) {
        val said = text.trim()
        if (said.isEmpty() && files.isEmpty()) return
        scope.launch {
            opened.await()
            val line = Outgoing(newId(), section, said, now(), files = files, where = where, reply = reply, agent = agent)
            if (answers != null) {
                store.addAnswered(answers, line.clientId)
                set { it.copy(answered = answeredKeys()) }
            }
            mine += line.clientId
            store.queue(line)
            change(section, ::said)
            show(section)
            awaitAloud()
            saveSoon()
            flushOutbox()
            if (!foreground) o.later(true)
        }
    }

    fun retry(clientId: String) {
        scope.launch {
            opened.await()
            val line = store.line(clientId) ?: return@launch
            store.setLine(clientId) { it.copy(state = LineState.QUEUED, error = null) }
            show(line.section)
            awaitAloud()
            flushOutbox()
        }
    }

    fun discard(clientId: String) {
        scope.launch {
            opened.await()
            val line = store.line(clientId) ?: return@launch
            if (clientId in posts) return@launch
            store.drop(clientId)
            store.dropAnswered(clientId)
            line.files.forEach { f -> f.local?.let { File(it).delete() } }
            set { it.copy(answered = answeredKeys()) }
            show(line.section)
            settleAloud()
            saveSoon()
        }
    }

    fun reconnect() {
        scope.launch {
            opened.await()
            dropInflight()
            flushLater?.cancel()
            flushTries = 0
            store.outbox.filter { it.state == LineState.FAILED }.forEach { line -> store.setLine(line.clientId) { it.copy(state = LineState.QUEUED, error = null) } }
            stopStream()
            hub = null
            showAll()
            kick()
        }
    }

    suspend fun stopTurn(section: String = MAIN): Boolean = ask { it.stopTurn(section) } == true

    private fun flushOutbox() {
        val hub = hub ?: return
        if (token == null || flushing?.isActive == true) return
        flushing = scope.launch {
            while (true) {
                val line = store.outbox.firstOrNull { it.state == LineState.QUEUED && it.clientId !in posts && !(hub.standby && it.files.isNotEmpty()) } ?: break
                when (post(hub, line)) {
                    Verdict.WAIT -> {
                        flushAgain()
                        return@launch
                    }
                    Verdict.UNPAIRED -> {
                        refuse()
                        return@launch
                    }
                    else -> flushTries = 0
                }
            }
            settleAloud()
        }
    }

    private fun flushAgain() {
        if (flushLater?.isActive == true) return
        val wait = min(o.retryMs, 1_000L shl min(flushTries++, 6))
        flushLater = scope.launch {
            delay(wait)
            scope.launch { flushOutbox() }
        }
    }

    private suspend fun post(hub: Hub, line: Outgoing): Verdict {
        val id = line.clientId
        val packed = try {
            pack(hub, line)
        } catch (e: HubError) {
            val means = verdict(e.status, e.message.orEmpty())
            val held = store.line(id) ?: return Verdict.TAKEN
            if (means == Verdict.FAIL) {
                store.markFailed(held, e.message.orEmpty())
                show(line.section)
            }
            return means
        }
        if (store.line(id) == null) return Verdict.TAKEN
        val post = Post(packed)
        posts[id] = post
        set { it.copy(sending = true) }
        if (flow.value.turns[line.section] == null) setTurn(line.section, "thinking", "", "")
        show(line.section)
        post.job = scope.launch {
            try {
                val reply = chat(hub, post)
                store.addMessages(line.section, turnMessages(post.line, reply, now()).filter { store.message(line.section, it.id) == null })
                store.drop(id)
                given(post.line)
                settle(post, Verdict.TAKEN)
                speak()
                readAloud(reply, line.created)
            } catch (e: HubError) {
                val had = store.line(id) == null
                val means = verdict(e.status, e.message.orEmpty())
                if (means == Verdict.FAIL) store.markFailed(post.line, e.message.orEmpty())
                settle(post, if (had && means != Verdict.FAIL) Verdict.TAKEN else means, over = means == Verdict.FAIL)
            }
        }
        scope.launch {
            var wait = TAKEN_MS
            while (true) {
                delay(wait)
                if (posts[id] !== post || store.line(id) == null) return@launch
                pullQuietly(hub, line.section)
                wait = min(wait * 2, TAKEN_MOST_MS)
            }
        }
        return post.taken.await()
    }

    private suspend fun chat(hub: Hub, post: Post): ChatReply {
        suspend fun go() = post.line.let { l -> hub.chat(l.section, l.text, l.clientId, l.files.map { it.id }, l.where, l.reply?.id, l.agent, o.aloud.on) }
        return try {
            go()
        } catch (e: HubError) {
            if (e.status != 404 || !e.message.orEmpty().startsWith("no such file")) throw e
            post.line = pack(hub, post.line, again = true)
            go()
        }
    }

    private suspend fun pack(hub: Hub, line: Outgoing, again: Boolean = false): Outgoing {
        if (line.files.isEmpty()) return line
        val files = line.files.map { f ->
            if (f.id.isNotEmpty() && !again) return@map f
            val local = f.local?.let(::File)?.takeIf { it.exists() } ?: throw HubError(404, o.fileGone)
            hub.upload(f.name, f.mediaType, local).copy(local = f.local)
        }
        store.setLine(line.clientId) { it.copy(files = files) }
        return line.copy(files = files)
    }

    private fun settle(post: Post, verdict: Verdict, over: Boolean = verdict == Verdict.TAKEN) {
        val section = post.line.section
        if (posts[post.line.clientId] === post) {
            posts.remove(post.line.clientId)
            set { it.copy(sending = posts.isNotEmpty()) }
            if (over && posts.values.none { it.line.section == section }) setTurn(section, null)
            show(section)
        }
        post.taken.complete(verdict)
        settleAloud()
        saveSoon()
    }

    private fun dropInflight() {
        val dropped = posts.values.toList()
        posts.clear()
        for (post in dropped) {
            post.job?.cancel()
            post.taken.complete(Verdict.WAIT)
        }
        flushing?.cancel()
        flushing = null
        if (dropped.isEmpty()) return
        set { it.copy(sending = false) }
        dropped.map { it.line.section }.distinct().forEach(::show)
    }

    private suspend fun askHanded(hub: Hub) {
        val open = store.handed.filter { it.clientId !in posts }
        if (open.isEmpty() || hub.standby) return
        val busy = hub.busy().map { it.conv }.toSet()
        for (line in open) {
            val own = store.messages(line.section).filter { it.clientId == line.clientId }
            val said = own.firstOrNull { it.role == "user" }
            if (said != null && own.none { it.role == "assistant" }) {
                if (convOf(line.section) in busy) continue
                val still = try {
                    hub.messages(line.section, after = said.id - 1)
                } catch (e: HubError) {
                    if (e.status == 404) null else throw e
                }
                if (still != null && still.none { it.clientId == line.clientId }) {
                    store.markFailed(line, o.notSent)
                    show(line.section)
                    continue
                }
            }
            store.drop(line.clientId)
            given(line)
        }
    }

    private fun given(line: Outgoing) = line.files.forEach { f ->
        val local = f.local?.let(::File) ?: return@forEach
        if (f.id.isEmpty() || !local.renameTo(seenAt(f.id).apply { parentFile?.mkdirs() })) local.delete()
    }

    private fun seenAt(id: String) = File(File(o.files, "seen"), id.filter { it.isLetterOrDigit() || it in "-_." })

    fun sweep(named: Set<String>) {
        scope.launch {
            opened.await()
            val held = named + (store.outbox + store.handed).flatMap { l -> l.files.mapNotNull { it.local } }.map { File(it).name }
            val old = { file: File, ms: Long -> file.lastModified() < System.currentTimeMillis() - ms }
            copies.listFiles().orEmpty().filter { it.name !in held && old(it, COPY_MS) }.forEach { it.delete() }
            File(o.files, "seen").listFiles().orEmpty().filter { old(it, SEEN_MS) }.forEach { it.delete() }
        }
    }

    suspend fun deliver(limitMs: Long): Boolean = withContext(o.dispatcher) {
        opened.await()
        withTimeoutOrNull(limitMs) {
            while (store.outbox.any { it.state == LineState.QUEUED }) {
                if (token == null || flow.value.link == Link.REFUSED) return@withTimeoutOrNull true
                if (hub == null) hub = pick()
                flushOutbox()
                delay(TAKEN_MS)
            }
            posts.values.mapNotNull { it.job }.forEach { it.join() }
            true
        }
        store.save()
        store.outbox.none { it.state == LineState.QUEUED }
    }

    fun hasWaiting(): Boolean = ::store.isInitialized && store.outbox.any { it.state == LineState.QUEUED }

    suspend fun answer(question: Question, choices: List<Int>, words: String = "", always: Boolean = false): String? = withContext(o.dispatcher) {
        val hub = hub ?: return@withContext OFFLINE_ANSWER
        val section = question.section ?: MAIN
        val quiet = !always && words.isBlank() && choices.isNotEmpty() && choices.all { it in question.quiet }
        dealing += question.id
        store.needs = store.needs?.filter { it.id != question.id }
        set { s -> s.copy(questions = s.questions.filter { it.id != question.id }, needs = store.needs) }
        if (!quiet) {
            setTurn(section, "thinking", "", "")
            answering++
            awaitAloud()
        }
        val asked = now()
        try {
            val reply = hub.answer(question.id, choices, words, always, newId(), o.aloud.on && !quiet)
            pullQuietly(hub, section)
            if (!quiet) readAloud(reply, asked)
            null
        } catch (e: HubError) {
            e.message
        } finally {
            dealing -= question.id
            if (!quiet) {
                answering--
                setTurn(section, null)
                settleAloud()
            }
            scope.launch { runCatching { syncDen(hub) } }
        }
    }

    suspend fun dismissTask(id: String): String? = withContext(o.dispatcher) {
        val hub = hub ?: return@withContext OFFLINE_ANSWER
        dealing += id
        store.needs = store.needs?.filter { it.id != id }
        set { it.copy(needs = store.needs) }
        try {
            hub.dismissTask(id)
            null
        } catch (e: HubError) {
            e.message
        } finally {
            dealing -= id
            scope.launch { runCatching { syncDen(hub) } }
        }
    }

    suspend fun act(act: JsonObject, section: String = MAIN, timeoutMs: Long = 10_000): Said<ActResult> = tell { it.act(act, section, timeoutMs) }

    suspend fun <T> tell(block: suspend (Hub) -> T): Said<T> {
        val hub = withContext(o.dispatcher) { hub } ?: return Said.No(0, OFFLINE_ANSWER)
        return try {
            Said.Ok(block(hub))
        } catch (e: HubError) {
            Said.No(e.status, e.message.orEmpty())
        }
    }

    suspend fun <T> ask(block: suspend (Hub) -> T): T? = (tell(block) as? Said.Ok)?.value

    suspend fun online(): Boolean = state.first { it.link != Link.STARTING }.link == Link.ONLINE

    fun kept(key: String): JsonObject? = kept[key] ?: parseJson(o.disk.read("kept-$key")).obj?.also { kept[key] = it }

    fun keep(key: String, value: JsonObject) {
        if (kept.put(key, value) == value) return
        scope.launch {
            val keys = (keptKeys() - "kept-$key" + "kept-$key").toMutableList()
            while (keys.size > KEPT_MOST) o.disk.remove(keys.removeAt(0))
            o.disk.write("kept-$key", value.toString())
            o.disk.write(KEPT, jsonOf("keys" to keys).toString())
        }
    }

    private fun keptKeys(): List<String> = parseJson(o.disk.read(KEPT)).obj?.texts("keys").orEmpty()

    suspend fun file(attached: Attached): File? {
        attached.local?.let(::File)?.takeIf { it.exists() }?.let { return it }
        if (attached.id.isEmpty()) return null
        val at = seenAt(attached.id)
        if (at.exists()) return at
        return ask { it.download(attached.id, at) }?.let { at }
    }

    fun copyFor(name: String): File = File(copies.apply { mkdirs() }, "${UUID.randomUUID()}-${name.filter { it.isLetterOrDigit() || it in "-_." }.takeLast(60)}")

    fun pairFrom(raw: String, opened: Boolean = false) {
        scope.launch {
            this@Engine.opened.await()
            val link = readPairing(raw)
            if (link == null) {
                set { it.copy(pairing = PairingState(fault = PairingFault.NOT_A_CODE)) }
                return@launch
            }
            if (opened && token != null && store.triedLink(linkKey(link))) return@launch
            if (link.host != null && link.host !in store.hubs && (opened || store.hubs.isNotEmpty())) {
                set { it.copy(pairing = PairingState(confirm = link)) }
                return@launch
            }
            pair(link)
        }
    }

    fun confirmHost(yes: Boolean) {
        scope.launch {
            val link = flow.value.pairing.confirm ?: return@launch
            if (yes) pair(link) else set { it.copy(pairing = PairingState()) }
        }
    }

    private suspend fun pair(link: Pairing) {
        if (flow.value.pairing.working) return
        val bases = link.host?.let(::listOf) ?: store.hubs
        if (bases.isEmpty()) {
            set { it.copy(pairing = PairingState(fault = PairingFault.NO_HUB)) }
            return
        }
        set { it.copy(pairing = PairingState(working = true)) }
        var fault = PairingFault.SILENT
        for (base in bases) {
            val paired = try {
                Hub(base, null, o.client).pair(link.code, o.deviceName)
            } catch (e: HubError) {
                when (e.status) {
                    403 -> fault = PairingFault.UNKNOWN_CODE
                    429 -> fault = PairingFault.TOO_MANY
                    0, 503 -> continue
                    else -> {
                        fault = PairingFault.REFUSED
                        continue
                    }
                }
                store.addTriedLink(linkKey(link))
                break
            }
            val before = store.device
            val oldToken = token
            lose(Link.STARTING)
            if (before != null && before.hub != base) {
                store.forgetHub()
                clearShown()
            }
            pairings++
            hubsFrom = null
            token = paired.token
            o.secrets.set(paired.token)
            store.setHubs((hubList(paired.hubs) + base).distinct())
            val device = Device(paired.deviceId, paired.deviceName, base)
            store.setDevice(device)
            store.addTriedLink(linkKey(link))
            store.save()
            o.linked(store.hubs, token)
            if (before != null && oldToken != null && before.id != device.id) scope.launch { runCatching { Hub(before.hub, oldToken, o.client).revokeDevice(before.id) } }
            set { it.copy(device = device, link = Link.STARTING, pairing = PairingState()) }
            round?.cancel()
            kick()
            return
        }
        set { it.copy(pairing = PairingState(fault = fault)) }
    }

    suspend fun unpair() = withContext(o.dispatcher) {
        opened.await()
        val device = store.device
        val was = token
        if (device != null && was != null) runCatching { Hub(device.hub, was, o.client).revokeDevice(device.id) }
        pairings++
        round?.cancel()
        lose(Link.UNPAIRED)
        token = null
        o.secrets.set(null)
        store.forgetAll()
        clearShown()
        copies.deleteRecursively()
        File(o.files, "seen").deleteRecursively()
        store.save()
        o.linked(store.hubs, null)
        set { it.copy(device = null, link = Link.UNPAIRED, answered = emptySet()) }
    }

    private fun listen(hub: Hub) {
        if (!foreground || (stream?.isActive == true && streamBase == hub.base)) return
        stream?.cancel()
        streamBase = hub.base
        stream = scope.launch {
            readTurns(hub)
            try {
                hub.events(o.pingS, onAlive = {}) { event -> withContext(o.dispatcher) { onEvent(hub, event) } }
            } catch (_: HubError) {
            }
            streamBase = null
            behind = true
            dropInflight()
            forgetLive()
            scope.launch {
                delay(o.streamRetryMs)
                kick()
            }
        }
    }

    private fun stopStream() {
        stream?.cancel()
        stream = null
        streamBase = null
        reading?.cancel()
        reading = null
        forgetLive()
    }

    private fun forgetLive() {
        val held = posts.values.map { it.line.section }.toSet()
        set { it.copy(busy = emptyList(), turns = it.turns.filterKeys { k -> k in held }) }
        spoken.keys.toList().forEach(::dropSpoken)
    }

    private fun readTurns(hub: Hub) {
        if (reading?.isActive == true) return
        reading = scope.launch {
            var wait = TURNS_MS
            while (true) {
                val asked = now()
                val live = try {
                    hub.turns()
                } catch (_: HubError) {
                    null
                }
                val whole = live != null && written.load(live, asked)
                followWords()
                showAll()
                if (whole) return@launch
                delay(wait)
                wait = min(wait * 2, o.retryMs)
            }
        }
    }

    private fun followWords() {
        for (t in written.list()) {
            newestAt.getOrPut(t.id) { t.message ?: store.newest(t.section) }
            if (t.done && t.id !in handovers) handovers[t.id] = scope.launch {
                delay(o.handoverMs)
                letGo(t.id)
                show(t.section)
            }
        }
        newestAt.keys.filter { written.one(it) == null }.forEach(::letGo)
    }

    private fun letGo(id: String) {
        written.settle(id)
        newestAt.remove(id)
        handovers.remove(id)?.cancel()
    }

    private fun handOver(section: String) {
        for (t in written.list()) {
            if (t.section != section || t.text.isEmpty()) continue
            val from = newestAt[t.id] ?: Long.MAX_VALUE
            val m = store.messages(section).lastOrNull { it.role == "assistant" && (it.id == t.reply || (it.id > from && t.clientId != null && it.clientId == t.clientId)) } ?: continue
            replyKeys[m.id] = "t${t.id}"
            written.settle(t.id)
            newestAt.remove(t.id)
            handovers.remove(t.id)?.cancel()
        }
    }

    private suspend fun onEvent(hub: Hub, event: JsonObject) {
        val section = event["section"].text
        when (val kind = event.text("kind")) {
            "turn", "turn_text" -> {
                if (!written.apply(event, now())) readTurns(hub)
                followWords()
                if (section == null) return
                if (kind == "turn") when (event.text("state")) {
                    "thinking", "doing" -> {
                        val was = flow.value.turns[section]
                        setTurn(section, event.text("state"), event["step"].text ?: was?.step.orEmpty(), event["tool"].text ?: was?.tool.orEmpty())
                    }
                    else -> {
                        val other = written.list().firstOrNull { it.section == section && !it.done }
                        if (other == null) setTurn(section, null) else other.steps.lastOrNull().let { setTurn(section, if (it == null) "thinking" else "doing", it?.step.orEmpty(), it?.tool.orEmpty()) }
                        scope.launch {
                            pullQuietly(hub, section)
                            runCatching { askHanded(hub) }
                        }
                    }
                }
                show(section)
            }
            "message" -> if (section != null && (event.whole("id") ?: Long.MAX_VALUE) > (store.cursor(section) ?: 0)) scope.launch { pullQuietly(hub, section) }
            "read" -> if (section != null) event.whole("id")?.let { readElsewhere(section, it) }
            "sections" -> scope.launch {
                runCatching { syncSections(hub) }
                showAll()
            }
            "question" -> {
                val raw = event.obj("question") ?: return
                val asked = Question(JsonObject(jsonOf("section" to section, "message" to event["message"]) + raw))
                if (asked.id.isEmpty()) return
                store.patchQuestion(asked)
                val rest = store.questions.filter { it.id != asked.id }
                store.questions = if (asked.answerable && asked.id !in dealing) listOf(asked) + rest else rest
                if (!asked.pending) store.needs = store.needs?.filter { it.id != asked.id }
                set { it.copy(questions = store.questions.filter(Question::answerable), needs = store.needs) }
                asked.section?.let(::show)
                saveSoon()
            }
            "needs" -> {
                store.needs = event.objects("needs").map(::Need).filter { it.id !in dealing }
                set { it.copy(needs = store.needs) }
                saveSoon()
            }
            "task" -> {
                val task = event.obj("task")?.let(::Task) ?: return
                store.tasks = listOf(task) + store.tasks.filter { it.id != task.id }
                set { it.copy(tasks = store.tasks) }
                saveSoon()
            }
            "panel" -> set { s -> s.copy(panels = s.panels + event.texts("modules").associateWith { (s.panels[it] ?: 0) + 1 }) }
            "busy" -> set { it.copy(busy = event.objects("turns").map(BusyTurn::from)) }
            "coach" -> set { it.copy(practice = it.practice + 1) }
            "live_words" -> hearWords(event)
        }
    }

    private fun hearWords(event: JsonObject) {
        val id = event["id"].words
        val text = event.text("text")
        if (event.text("state") == "gone" || text.isEmpty()) return dropSpoken(id)
        spoken.remove(id)?.second?.cancel()
        val words = LiveWords(id, text, event.text("section").ifEmpty { MAIN }, event.number("since") ?: now(), event["persona"].text?.ifEmpty { null })
        spoken[id] = words to scope.launch {
            delay(((event.number("ttl_s")?.takeIf { it > 0 } ?: 6.0) * 1000).toLong())
            dropSpoken(id)
        }
        showWords(words.section)
    }

    private fun dropSpoken(id: String) {
        val (words, timer) = spoken.remove(id) ?: return
        timer.cancel()
        showWords(words.section)
    }

    private fun showWords(section: String) {
        if (section == PRACTICE) set { it.copy(practiceLive = spoken.values.lastOrNull { w -> w.first.section == PRACTICE }?.first) } else show(section)
    }

    fun heardWords(ids: Set<String>?) {
        scope.launch { spoken.values.map { it.first }.filter { it.section == PRACTICE && (ids == null || it.id in ids) }.forEach { dropSpoken(it.id) } }
    }

    fun look(pane: String, section: String?, seeing: Boolean = false, atEnd: Boolean = false) {
        scope.launch {
            opened.await()
            val was = looks[pane]
            if (section == null) looks.remove(pane) else looks[pane] = Look(section, seeing, atEnd)
            if (was != null && was.section != section) {
                leaving.remove(was.section)?.cancel()
                leaving[was.section] = scope.launch {
                    delay(o.leaveMs)
                    if (looks.values.none { it.section == was.section }) change(was.section, ::left)
                }
            }
            if (section != null) see(section)
        }
    }

    private fun see(section: String) {
        if (!foreground || looks.values.none { it.section == section && it.seeing && it.atEnd }) return
        change(section) { seenTo(it, store.newest(section)) }
    }

    private fun change(section: String, how: (Mark) -> Mark) {
        val held = store.marks[section] ?: return
        val next = how(held)
        if (next != held) mark(section, next)
    }

    private fun mark(section: String, mark: Mark) {
        store.setMark(section, mark)
        set { it.copy(unread = store.marks.mapValues { m -> m.value.line }) }
        saveSoon()
        if (mark.share) shareSoon()
    }

    private fun readElsewhere(section: String, id: Long) = change(section) { m -> elsewhere(m, id, store.messages(section).filter { it.role == "assistant" }.map { it.id }) }

    private fun shareSoon() {
        if (sharing?.isActive == true) return
        sharing = scope.launch {
            delay(o.shareMs)
            val hub = hub ?: return@launch
            if (reads == null) return@launch
            for ((section, mark) in store.marks) {
                if (!mark.share) continue
                val read = try {
                    hub.markRead(section, mark.read)
                } catch (_: HubError) {
                    continue
                }
                val now = store.marks[section]
                if (read >= mark.read && now != null && now.share && now.read == mark.read) store.setMark(section, now.copy(share = false))
            }
        }
    }

    private fun takeIn(section: String) {
        val held = store.marks[section] ?: return
        val fresh = store.takeFresh(section).ifEmpty { return }
        val seeing = if (foreground) looks.values.filter { it.section == section && it.seeing } else emptyList()
        val list = fresh.mapNotNull { f ->
            val m = store.message(section, f.id)?.takeUnless { it.superseded } ?: return@mapNotNull null
            val from = if (m.role == "assistant") From.THEIRS else if (m.role == "user" && !f.sent && m.source != "schedule") From.OWN else From.OTHER
            Arrival(f.id, from, !behind && seeing.any { it.atEnd }, !behind && seeing.isNotEmpty())
        }
        val next = arrived(held, list)
        if (next != held) mark(section, next)
    }

    private fun setTurn(section: String, state: String?, step: String = "", tool: String = "") = set { s ->
        s.copy(turns = if (state == null) s.turns - section else s.turns + (section to Turn(state, step, tool, s.turns[section]?.since ?: now())))
    }

    private fun speak() {
        if (!foreground) return
        talking?.cancel()
        set { it.copy(speaking = true) }
        talking = scope.launch {
            delay(o.speakMs)
            set { it.copy(speaking = false) }
        }
    }

    private fun answeredKeys() = store.answered.map { it.key }.toSet()

    private fun awaitAloud() {
        if (!o.aloud.on || flow.value.link == Link.REFUSED) return
        awaited = true
        o.aloud.waiting(true)
    }

    private fun settleAloud() {
        if (!awaited || answering > 0 || posts.isNotEmpty() || (flow.value.link != Link.REFUSED && store.outbox.any { it.state == LineState.QUEUED })) return
        awaited = false
        o.aloud.waiting(false)
    }

    private fun readAloud(reply: ChatReply, asked: Double) {
        if (reply.reply.isBlank() || now() - asked > ALOUD_S || !o.aloud.on) return
        o.aloud.say(reply.id, reply.reply, reply.persona, asked)
    }

    private fun showAll() = (store.sections.map { it.id } + store.outbox.map { it.section } + MAIN).distinct().forEach(::show)

    private fun show(section: String) {
        takeIn(section)
        handOver(section)
        set { it.copy(lines = it.lines + (section to linesOf(section)), unread = store.marks.mapValues { m -> m.value.line }) }
        see(section)
    }

    private fun linesOf(section: String): List<Shown> = buildList {
        for (m in store.messages(section)) {
            if (m.superseded) continue
            val client = m.clientId
            if (m.role == "user" && client != null) spoken.remove(client)?.second?.cancel()
            val key = if (m.role == "user" && client != null && client in mine) "o$client" else replyKeys[m.id] ?: "m${m.id}"
            val at = "$section ${m.id}"
            val had = rows[at]
            if (had != null && had.first === m && had.second.key == key) {
                add(had.second)
                continue
            }
            add(Shown(key, m.id, m.role, m.text, m.ts, m.meta, m.speaker, clientId = client).also { rows[at] = m to it })
        }
        for (l in store.outbox) {
            if (l.section != section) continue
            mine += l.clientId
            val state = if (l.state == LineState.FAILED) ShownState.FAILED else if (l.clientId in posts) ShownState.SENDING else ShownState.QUEUED
            val meta = JsonObject(
                buildMap {
                    if (l.files.isNotEmpty()) put("attachments", json.encodeToJsonElement(ListSerializer(Attached.serializer()), l.files))
                    l.reply?.let { put("reply_to", json.encodeToJsonElement(ReplyLink.serializer(), it)) }
                },
            )
            add(Shown("o${l.clientId}", null, "user", l.text, l.created, meta, null, state, l.clientId, l.error, held = hub?.standby == true && l.files.isNotEmpty()))
        }
        for ((words, _) in spoken.values) if (words.section == section) add(Shown("w${words.id}", null, "user", words.text, words.since, persona = words.persona, state = ShownState.LIVE, clientId = words.id))
        for (t in written.list()) if (t.section == section && t.text.isNotEmpty()) add(Shown("t${t.id}", null, "assistant", t.text, t.since, persona = t.persona, state = ShownState.LIVE, live = t))
    }

    private fun saveSoon() {
        if (saving?.isActive == true) return
        saving = scope.launch {
            delay(400)
            store.save()
        }
    }

    companion object {
        const val PRACTICE = "practice"
        private const val COPY_MS = 24 * 3_600_000L
private const val SEEN_MS = 30 * 24 * 3_600_000L
private const val OFFLINE_ANSWER = "Can't reach the hub"
        private const val KEPT = "kept"
        private const val KEPT_MOST = 48
        private const val TAKEN_MS = 700L
        private const val TAKEN_MOST_MS = 5_000L
        private const val TURNS_MS = 250L
        private const val ALOUD_S = 30 * 60

        private fun linkKey(link: Pairing) = "${link.host.orEmpty()} ${link.code}"
        fun convOf(section: String) = if (section == MAIN) "main" else "sec-$section"
    }
}
