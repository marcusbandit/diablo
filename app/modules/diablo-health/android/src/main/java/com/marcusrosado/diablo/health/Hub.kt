package com.marcusrosado.diablo.health

import android.content.Context
import android.content.SharedPreferences
import com.marcusrosado.diablo.wire.HubProof
import com.marcusrosado.diablo.wire.hubProof
import java.util.concurrent.TimeUnit
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject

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

  private val JSON = "application/json".toMediaType()
  @Volatile private var http: OkHttpClient? = null

  private fun client(context: Context): OkHttpClient = http ?: HubProof.client(hubProof(context.applicationContext))
    .connectTimeout(4, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).build().also { http = it }

  /** Sends one JSON body to the first hub that answers, the Pi and then the standby. */
  fun post(context: Context, path: String, body: JSONObject): JSONObject {
    val token = token(context) ?: throw Failure("not paired")
    val list = hubs(context).ifEmpty { throw Failure("no hub") }
    val data = body.toString().toByteArray()
    var last: Exception? = null
    for (hub in list) {
      try {
        val ask = Request.Builder().url("$hub$path").header(HubProof.TOKEN_HEADER, token).post(data.toRequestBody(JSON)).build()
        client(context).newCall(ask).execute().use { answer ->
          if (answer.code in 400..499) throw Refused("the hub refused the report (${answer.code})")
          if (!answer.isSuccessful) throw Failure("the hub answered ${answer.code}")
          return JSONObject(answer.body?.string().orEmpty())
        }
      } catch (e: Refused) {
        throw e
      } catch (e: Exception) {
        last = e
      }
    }
    throw last ?: Failure("no hub answered")
  }
}
