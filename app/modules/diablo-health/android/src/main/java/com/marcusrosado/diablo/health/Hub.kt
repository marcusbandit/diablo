package com.marcusrosado.diablo.health

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** The hubs and this device's token, handed over by the app, and the line that posts to them. */
object Hub {
  const val PREFS = "diablo-health"

  class Failure(message: String) : Exception(message)

  /** The hub answered and said no: the next hub would only say the same, or that it is a standby. */
  class Refused(message: String) : Exception(message)

  fun prefs(context: Context): SharedPreferences = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

  fun save(context: Context, hubs: List<String>, token: String?) {
    prefs(context).edit()
      .putString("hubs", JSONArray(hubs).toString())
      .putString("token", token)
      .apply()
  }

  fun paired(context: Context): Boolean = token(context) != null && hubs(context).isNotEmpty()

  private fun hubs(context: Context): List<String> {
    val raw = prefs(context).getString("hubs", null) ?: return emptyList()
    val list = JSONArray(raw)
    return (0 until list.length()).map { list.getString(it).trimEnd('/') }.filter { it.isNotEmpty() }
  }

  private fun token(context: Context): String? = prefs(context).getString("token", null)

  /** Sends one JSON body to the first hub that answers, the Pi and then the standby. */
  fun post(context: Context, path: String, body: JSONObject): JSONObject {
    val token = token(context) ?: throw Failure("not paired")
    val list = hubs(context).ifEmpty { throw Failure("no hub") }
    val data = body.toString().toByteArray()
    var last: Exception? = null
    for (hub in list) {
      try {
        val conn = URL("$hub$path").openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.connectTimeout = 4000
        conn.readTimeout = 30000
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", "application/json")
        conn.setRequestProperty("X-Diablo-Token", token)
        conn.outputStream.use { it.write(data) }
        val code = conn.responseCode
        if (code in 400..499) throw Refused("the hub refused the report ($code)")
        if (code !in 200..299) throw Failure("the hub answered $code")
        return JSONObject(conn.inputStream.use { it.readBytes() }.decodeToString())
      } catch (e: Refused) {
        throw e
      } catch (e: Exception) {
        last = e
      }
    }
    throw last ?: Failure("no hub answered")
  }
}
