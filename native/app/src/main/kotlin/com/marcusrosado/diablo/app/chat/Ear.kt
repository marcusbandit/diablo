package com.marcusrosado.diablo.app.chat

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.marcusrosado.diablo.assist.Question
import com.marcusrosado.diablo.assist.Talk
import com.marcusrosado.diablo.assist.Timed

enum class Hears { LISTENING, THINKING }

class Ear(private val context: Context) {
    class Heard(val text: String, val why: String?, val timed: Timed?, val cut: Boolean = false)

    var phase by mutableStateOf<Hears?>(null)
        private set
    var words by mutableStateOf("")
        private set
    var owner by mutableStateOf<Any?>(null)
        private set
    private var begun = false
    private var done: ((Heard) -> Unit)? = null

    init {
        Talk.listen { now ->
            if (owner == null) return@listen
            if (now.dictating) {
                begun = true
                phase = if (now.phase == Talk.Phase.LISTENING) Hears.LISTENING else Hears.THINKING
                words = now.heard
            } else if (begun) end()
        }
        Talk.dictated = { text, why, timed ->
            val tell = done
            end()
            tell?.invoke(Heard(text, why, timed))
        }
    }

    val allowed: Boolean get() = Talk.micAllowed(context)

    fun open(by: Any, patient: Boolean = false, answers: Question? = null, waitMs: Int? = null, then: (Heard) -> Unit) {
        val before = done?.takeIf { owner != by && words.isNotBlank() }
        val said = words.trim()
        end()
        before?.invoke(Heard(said, null, null, cut = true))
        done = then
        owner = by
        begun = false
        words = ""
        phase = Hears.LISTENING
        if (waitMs == null) Talk.dictate(context, patient, answers) else Talk.dictate(context, patient, answers, waitMs)
    }

    fun finish() = Talk.finishHearing()

    fun drop(by: Any) {
        if (owner !== by) return
        end()
        Talk.stopDictating()
    }

    private fun end() {
        phase = null
        words = ""
        owner = null
        begun = false
        done = null
    }
}
