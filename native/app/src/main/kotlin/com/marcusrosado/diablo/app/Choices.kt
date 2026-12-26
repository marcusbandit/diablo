package com.marcusrosado.diablo.app

import android.content.Context
import androidx.compose.runtime.State
import androidx.compose.runtime.mutableStateOf

class Choices(context: Context) {
    private val prefs = context.getSharedPreferences("choices", Context.MODE_PRIVATE)
    private val said = mutableStateOf(prefs.getBoolean("aloud", false))
    private val picked = mutableStateOf(prefs.getString("agent", null))
    private val met = mutableStateOf(prefs.getBoolean("welcome", false))

    val aloud: State<Boolean> get() = said
    val agent: State<String?> get() = picked
    val welcomed: State<Boolean> get() = met

    fun setAloud(on: Boolean) {
        said.value = on
        prefs.edit().putBoolean("aloud", on).apply()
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
