package com.marcusrosado.diablo.app

import android.content.Context
import androidx.compose.runtime.State
import androidx.compose.runtime.mutableStateOf

data class Io(val listening: Boolean, val speaking: Boolean, val handsFree: Boolean)

class Choices(context: Context) {
    private val prefs = context.getSharedPreferences("choices", Context.MODE_PRIVATE)
    private val said = mutableStateOf(prefs.getBoolean("aloud", false))
    private val picked = mutableStateOf(prefs.getString("agent", null))
    private val met = mutableStateOf(prefs.getBoolean("welcome", false))

    private val coach = mutableStateOf(Io(prefs.getBoolean("io_listening", false), prefs.getBoolean("io_speaking", false), prefs.getBoolean("io_hands_free", true)))

    val io: State<Io> get() = coach
    val aloud: State<Boolean> get() = said
    val agent: State<String?> get() = picked
    val welcomed: State<Boolean> get() = met

    fun setAloud(on: Boolean) {
        said.value = on
        prefs.edit().putBoolean("aloud", on).apply()
    }

    fun setIo(io: Io) {
        coach.value = io
        prefs.edit().putBoolean("io_listening", io.listening).putBoolean("io_speaking", io.speaking).putBoolean("io_hands_free", io.handsFree).apply()
    }

    fun setAgent(who: String?) {
        picked.value = who
        prefs.edit().putString("agent", who).apply()
    }

    fun setWelcomed() {
        met.value = true
        prefs.edit().putBoolean("welcome", true).apply()
    }
}
