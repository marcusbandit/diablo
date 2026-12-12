package com.marcusrosado.diablo.watch

import android.content.Context

/** What the watch keeps between launches, in the app's private preferences. */
class Store(context: Context) {
    private val prefs = context.getSharedPreferences("diablo-watch", Context.MODE_PRIVATE)

    var token: String?
        get() = prefs.getString("token", null)
        set(value) = prefs.edit().putString("token", value).apply()

    var deviceId: Int
        get() = prefs.getInt("device_id", 0)
        set(value) = prefs.edit().putInt("device_id", value).apply()

    var deviceName: String
        get() = prefs.getString("device_name", "") ?: ""
        set(value) = prefs.edit().putString("device_name", value).apply()

    /** A hub a pairing link named. */
    var pairedHub: String?
        get() = prefs.getString("paired_hub", null)
        set(value) = prefs.edit().putString("paired_hub", value).apply()

    var onboarded: Boolean
        get() = prefs.getBoolean("onboarded", false)
        set(value) = prefs.edit().putBoolean("onboarded", value).apply()

    var speak: Boolean
        get() = prefs.getBoolean("speak", true)
        set(value) = prefs.edit().putBoolean("speak", value).apply()

    /** The pending questions and waiting cards the tile and complication last saw. */
    var waiting: Int
        get() = prefs.getInt("waiting", 0)
        set(value) = prefs.edit().putInt("waiting", value).apply()

    var named: List<String>
        get() = (prefs.getString("hubs", "") ?: "").split(",").filter { it.isNotEmpty() }
        set(value) = prefs.edit().putString("hubs", value.joinToString(",")).apply()

    val paired get() = token != null

    fun hubs(): List<String> = (named + listOfNotNull(pairedHub)).distinct()

    fun forget() {
        named = hubs()
        prefs.edit().remove("token").remove("device_id").remove("device_name").remove("paired_hub").apply()
    }
}
