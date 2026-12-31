package com.marcusrosado.diablo.watch

import android.app.Application
import android.app.KeyguardManager
import android.content.ComponentName
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.wear.tiles.TileService
import androidx.wear.watchface.complications.datasource.ComplicationDataSourceUpdateRequester
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class Problem { Unpaired, Away, NoMic, Unheard, Failed, Slow }

/** Where a talk is: listening, turning speech into words, waiting on him, or done. */
sealed interface Talk {
    data object Idle : Talk
    data object Listening : Talk
    data object Hearing : Talk
    data class Thinking(val said: String) : Talk
    data class Answered(val said: String, val reply: Reply, val speaking: Boolean) : Talk
    data class Trouble(val problem: Problem, val said: String = "") : Talk
}

class WatchModel(app: Application) : AndroidViewModel(app) {
    val hub = Hub(app)
    private val voice = Voice(app)

    var paired by mutableStateOf(hub.store.paired)
        private set
    var onboarded by mutableStateOf(hub.store.onboarded)
        private set
    var speak by mutableStateOf(hub.store.speak)
        private set
    var lines by mutableStateOf<List<Line>>(emptyList())
        private set
    var asks by mutableStateOf<List<Ask>>(emptyList())
        private set
    var reminders by mutableStateOf<List<Reminder>>(emptyList())
        private set
    var loaded by mutableStateOf(false)
        private set
    var away by mutableStateOf(false)
        private set
    var route by mutableStateOf<String?>(null)
        private set
    var talk by mutableStateOf<Talk>(Talk.Idle)
        private set
    /** How loud he is right now while listening, 0 to 1. */
    var level by mutableFloatStateOf(0f)
        private set
    var link by mutableStateOf<Link>(Link.Idle)
        private set
    /** The watch is dimmed: draw still and quiet. */
    var ambient by mutableStateOf(false)
        private set

    /** How the watch gets paired, step by step, with no typing on the watch. */
    sealed interface Link {
        data object Idle : Link
        /** Looking for the phone app over Bluetooth. */
        data object Looking : Link
        /** A pairing link came, from the phone or an approval; trading it for this watch's key. */
        data object Joining : Link
        /** Waiting for Marcus to approve the number shown, on his phone or desktop. */
        data class Asking(val match: String) : Link
        data object Connected : Link
        data class Failed(val why: Fail) : Link
    }

    enum class Fail { Away, Denied, Expired, Busy, Other }

    private var job: Job? = null
    private var linkJob: Job? = null
    private val bridge = PhoneBridge(app)

    fun dim(on: Boolean) {
        ambient = on
    }

    /** How loud his voice is right now while a reply plays, 0 to 1. */
    fun voiceLevel(): Float = voice.level()

    fun finishOnboarding() {
        hub.store.onboarded = true
        onboarded = true
    }

    fun speakReplies(on: Boolean) {
        hub.store.speak = on
        speak = on
    }

    fun foreground(on: Boolean) {
        if (on) hub.net.hold() else hub.net.release()
    }

    private fun problem(e: Throwable): Problem = when (e) {
        is Hub.Unpaired -> Problem.Unpaired
        is Hub.Away -> Problem.Away
        is Hub.Failure -> if (e.message == Hub.SLOW) Problem.Slow else Problem.Failed
        else -> Problem.Failed
    }

    private fun lost(e: Throwable) {
        if (e is Hub.Unpaired && hub.store.paired) {
            hub.store.forget()
            hub.net.reset()
            paired = false
        }
    }

    fun refresh() {
        if (!hub.store.paired) return
        viewModelScope.launch {
            try {
                val (l, a, r) = withContext(Dispatchers.IO) {
                    val l = async { hub.messages() }
                    val q = async { hub.questions() }
                    val t = async { runCatching { hub.tasks() }.getOrDefault(emptyList()) }
                    val r = async { runCatching { hub.reminders() }.getOrDefault(emptyList()) }
                    Triple(l.await(), q.await() + t.await(), r.await())
                }
                lines = l.reversed()
                asks = a
                reminders = r
                away = false
                loaded = true
                waiting(a.size)
            } catch (e: Exception) {
                lost(e)
                away = e is Hub.Away
                loaded = true
            }
            route = hub.route
        }
    }

    private fun waiting(n: Int) {
        val ctx = getApplication<Application>()
        if (hub.store.waiting == n) return
        hub.store.waiting = n
        runCatching { TileService.getUpdater(ctx).requestUpdate(TalkTile::class.java) }
        runCatching {
            ComplicationDataSourceUpdateRequester.create(ctx, ComponentName(ctx, TalkComplication::class.java)).requestUpdateAll()
        }
    }

    /** Pairs from a diablo://pair link or a code, as the phone app hands it over or a test opens it. */
    fun pair(input: String) {
        val parsed = PairCode.parse(input)
        if (parsed == null) {
            link = Link.Failed(Fail.Other)
            return
        }
        linkJob?.cancel()
        linkJob = viewModelScope.launch { join(parsed, near = true) }
    }

    private suspend fun join(parsed: PairCode.Parsed, secret: String? = null, near: Boolean = false) {
        link = Link.Joining
        link = try {
            withContext(Dispatchers.IO) { hub.pair(parsed.code, parsed.host, secret, near) }
            paired = true
            refresh()
            Link.Connected
        } catch (e: Hub.Refused) {
            Link.Failed(if (e.status == 429) Fail.Busy else if (e.status in 400..499) Fail.Expired else Fail.Other)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Link.Failed(if (problem(e) == Problem.Away) Fail.Away else Fail.Other)
        }
    }

    /**
     * Connects this watch with no typing: the phone app hands over a pairing link when it is in
     * reach; otherwise the hub asks Marcus to approve the number the watch shows.
     */
    fun connect() {
        if (link is Link.Looking || link is Link.Joining || link is Link.Asking) return
        linkJob?.cancel()
        linkJob = viewModelScope.launch {
            link = Link.Looking
            when (val answer = withContext(Dispatchers.IO) { bridge.ask() }) {
                is PhoneBridge.Answer.Link -> {
                    val parsed = PairCode.parse(answer.link)
                    if (parsed != null) join(parsed, answer.secret, near = answer.secret == null) else approve()
                }
                PhoneBridge.Answer.Away -> link = Link.Failed(Fail.Away)
                PhoneBridge.Answer.NoPhone, PhoneBridge.Answer.Unpaired -> approve()
            }
        }
    }

    private suspend fun approve() {
        val ticket = try {
            withContext(Dispatchers.IO) { hub.pairAsk() }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Hub.Refused) {
            link = Link.Failed(if (e.status == 429) Fail.Busy else Fail.Other)
            return
        } catch (e: Exception) {
            link = Link.Failed(if (problem(e) == Problem.Away) Fail.Away else Fail.Other)
            return
        }
        link = Link.Asking(ticket.match)
        val until = android.os.SystemClock.elapsedRealtime() + ticket.ttlS * 1000L
        while (true) {
            delay(ASK_POLL_MS)
            if (android.os.SystemClock.elapsedRealtime() >= until) {
                link = Link.Failed(Fail.Expired)
                return
            }
            val (state, found) = try {
                withContext(Dispatchers.IO) { hub.pairAskState(ticket.id) }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                continue
            }
            when (state) {
                "waiting" -> continue
                "approved" -> {
                    val parsed = found?.let { PairCode.parse(it) }
                    if (parsed == null) link = Link.Failed(Fail.Other) else join(parsed.copy(host = parsed.host?.takeIf { it in hub.store.hubs() }), near = true)
                    return
                }
                "denied" -> {
                    link = Link.Failed(Fail.Denied)
                    return
                }
                else -> {
                    link = Link.Failed(Fail.Expired)
                    return
                }
            }
        }
    }

    /** The app left the screen: a turn still thinking carries on, but nothing listens, speaks or asks to pair. */
    fun away() {
        if (talk == Talk.Listening || talk == Talk.Hearing) endTalk() else hush()
        if (link is Link.Looking || link is Link.Asking) stopConnecting()
    }

    /** Leaves the pairing screen: stops asking, and forgets a finished or failed attempt. */
    fun stopConnecting() {
        linkJob?.cancel()
        linkJob = null
        link = Link.Idle
    }

    fun unpair() {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { hub.unpair() }
            paired = false
            link = Link.Idle
            lines = emptyList()
            asks = emptyList()
            reminders = emptyList()
            waiting(0)
        }
    }

    /** Listens for one line, then sends it. */
    fun listen() {
        if (!hub.store.paired) {
            talk = Talk.Trouble(Problem.Unpaired)
            return
        }
        if (talk == Talk.Listening) return
        voice.stop()
        job?.cancel()
        voice.hush()
        talk = Talk.Listening
        level = 0f
        job = viewModelScope.launch {
            val heard = withContext(Dispatchers.IO) {
                voice.listen { level = it }
            }
            when (heard) {
                Voice.Heard.NoMic -> talk = Talk.Trouble(Problem.NoMic)
                Voice.Heard.Nothing -> talk = Talk.Trouble(Problem.Unheard)
                is Voice.Heard.Clip -> {
                    val locked = getApplication<Application>().getSystemService(KeyguardManager::class.java).run { isKeyguardLocked || isDeviceLocked }
                    talk = Talk.Hearing
                    val text = try {
                        withContext(Dispatchers.IO) { hub.transcribe(heard.wav) }
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        lost(e)
                        talk = Talk.Trouble(problem(e))
                        return@launch
                    }
                    if (text.isBlank()) {
                        talk = Talk.Trouble(Problem.Unheard)
                        return@launch
                    }
                    turn(text) { hub.chat(text, spoken = true, locked = locked) }
                }
            }
        }
    }

    fun noMic() {
        talk = Talk.Trouble(Problem.NoMic)
    }

    /** Ends listening now and sends what was said. */
    fun doneSpeaking() = voice.stop()

    fun send(text: String) {
        if (text.isBlank()) return
        job?.cancel()
        voice.hush()
        job = viewModelScope.launch { turn(text) { hub.chat(text, spoken = false) } }
    }

    fun answer(ask: Ask, picks: List<Int>, words: String) {
        val said = (picks.mapNotNull { ask.options.getOrNull(it)?.label } + listOf(words.trim()))
            .filter { it.isNotEmpty() }.joinToString(", ")
        asks = asks.filter { it.id != ask.id }
        job?.cancel()
        voice.hush()
        job = viewModelScope.launch { turn(said) { hub.answer(ask, picks, words) } }
    }

    private suspend fun turn(said: String, call: () -> Reply) {
        talk = Talk.Thinking(said)
        val reply = try {
            withContext(Dispatchers.IO) { call() }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            lost(e)
            val trouble = if (e is Hub.Failure && e.message == Hub.DROPPED) Problem.Slow else problem(e)
            talk = Talk.Trouble(trouble, said)
            return
        }
        route = hub.route
        talk = Talk.Answered(said, reply, speaking = speak && reply.text.isNotBlank())
        refresh()
        if (speak && reply.text.isNotBlank()) {
            try {
                val wav = withContext(Dispatchers.IO) { hub.speech(reply.text, reply.persona) }
                voice.play(wav)
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
            }
            (talk as? Talk.Answered)?.let { if (it.reply === reply) talk = it.copy(speaking = false) }
        }
    }

    fun hush() {
        voice.hush()
        (talk as? Talk.Answered)?.let { talk = it.copy(speaking = false) }
    }

    fun endTalk() {
        job?.cancel()
        voice.stop()
        voice.hush()
        talk = Talk.Idle
    }

    companion object {
        private const val ASK_POLL_MS = 2_000L
    }

    override fun onCleared() {
        voice.stop()
        voice.hush()
        hub.net.release()
    }
}
