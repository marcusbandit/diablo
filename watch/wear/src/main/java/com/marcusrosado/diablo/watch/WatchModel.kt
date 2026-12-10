package com.marcusrosado.diablo.watch

import android.app.Application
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
    var pairing by mutableStateOf<PairState>(PairState.Idle)
        private set

    sealed interface PairState {
        data object Idle : PairState
        data object Working : PairState
        data object Done : PairState
        data class Failed(val problem: Problem, val badCode: Boolean = false, val locked: Boolean = false) : PairState
    }

    private var job: Job? = null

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

    fun pair(input: String) {
        val parsed = PairCode.parse(input)
        if (parsed == null) {
            pairing = PairState.Failed(Problem.Failed, badCode = true)
            return
        }
        pairing = PairState.Working
        viewModelScope.launch {
            pairing = try {
                withContext(Dispatchers.IO) { hub.pair(parsed.code, parsed.host) }
                paired = true
                refresh()
                PairState.Done
            } catch (e: Hub.Refused) {
                when (e.status) {
                    429 -> PairState.Failed(Problem.Failed, locked = true)
                    in 400..499 -> PairState.Failed(Problem.Failed, badCode = true)
                    else -> PairState.Failed(Problem.Failed)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                PairState.Failed(problem(e))
            }
        }
    }

    fun clearPairing() {
        pairing = PairState.Idle
    }

    fun unpair() {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { hub.unpair() }
            paired = false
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
                    turn(text) { hub.chat(text, spoken = true) }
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

    override fun onCleared() {
        voice.stop()
        voice.hush()
        hub.net.release()
    }
}
