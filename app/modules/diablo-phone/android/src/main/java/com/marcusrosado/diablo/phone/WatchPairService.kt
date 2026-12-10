package com.marcusrosado.diablo.phone

import android.content.Context
import android.util.Log
import com.google.android.gms.tasks.Task
import com.google.android.gms.tasks.Tasks
import com.google.android.gms.wearable.WearableListenerService
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

class WatchPairService : WearableListenerService() {
  override fun onRequest(nodeId: String, path: String, request: ByteArray): Task<ByteArray>? {
    if (path != PATH) return null
    val context = applicationContext
    return Tasks.call(work) { answer(context).toString().toByteArray(Charsets.UTF_8) }
  }

  private fun answer(context: Context): JSONObject {
    val token = PhoneLink.token(context)
    val hubs = PhoneLink.hubs(context)
    if (token == null || hubs.isEmpty()) return JSONObject().put("error", "unpaired")
    var refused = false
    for (hub in hubs) {
      try {
        val link = code(hub, token)
        if (!link.isNullOrBlank()) return JSONObject().put("link", link)
      } catch (e: Refused) {
        refused = true
      } catch (e: Exception) {
        Log.i(TAG, "no pairing code from $hub: ${e.message}")
      }
    }
    return JSONObject().put("error", if (refused) "unpaired" else "away")
  }

  private class Refused : Exception()

  private fun code(hub: String, token: String): String? {
    val body = "{}".toByteArray(Charsets.UTF_8)
    val conn = URL("$hub/v1/pair/code").openConnection() as HttpURLConnection
    try {
      conn.requestMethod = "POST"
      conn.connectTimeout = 5_000
      conn.readTimeout = 10_000
      conn.doOutput = true
      conn.setRequestProperty("X-Diablo-Token", token)
      conn.setRequestProperty("Content-Type", "application/json")
      conn.setFixedLengthStreamingMode(body.size)
      conn.outputStream.use { it.write(body) }
      val status = conn.responseCode
      if (status == 401 || status == 403) throw Refused()
      if (status !in 200..299) throw IOException("the hub answered $status")
      val text = conn.inputStream.use { s -> ByteArrayOutputStream().also { s.copyTo(it) }.toString("UTF-8") }
      return JSONObject(text).optString("link").ifBlank { null }
    } finally {
      conn.disconnect()
    }
  }

  companion object {
    private const val TAG = "DiabloWatchPair"
    const val PATH = "/diablo/pair"
    private val work = Executors.newSingleThreadExecutor { r -> Thread(r, "diablo-watch-pair").apply { isDaemon = true } }
  }
}
