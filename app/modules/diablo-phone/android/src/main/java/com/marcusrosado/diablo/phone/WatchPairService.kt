package com.marcusrosado.diablo.phone

import android.content.Context
import android.util.Log
import com.google.android.gms.tasks.Task
import com.google.android.gms.tasks.Tasks
import com.google.android.gms.wearable.WearableListenerService
import com.marcusrosado.diablo.wire.HubProof
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException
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
        val made = code(hub, token)
        val link = made.optString("link").ifBlank { null } ?: continue
        return JSONObject().put("link", link).apply { made.optString("secret").ifBlank { null }?.let { put("secret", it) } }
      } catch (e: Refused) {
        refused = true
      } catch (e: Exception) {
        Log.i(TAG, "no pairing code from $hub: ${e.message}")
      }
    }
    return JSONObject().put("error", if (refused) "unpaired" else "away")
  }

  private class Refused : Exception()

  private fun code(hub: String, token: String): JSONObject {
    val ask = Request.Builder().url("$hub/v1/pair/code?watch=1").header(HubProof.TOKEN_HEADER, token)
      .post("{}".toRequestBody("application/json".toMediaType())).build()
    PhoneLink.client(applicationContext, connectMs = 5_000, readMs = 10_000).newCall(ask).execute().use { answer ->
      if (answer.code == 401 || answer.code == 403) throw Refused()
      if (!answer.isSuccessful) throw IOException("the hub answered ${answer.code}")
      return JSONObject(answer.body?.string().orEmpty())
    }
  }

  companion object {
    private const val TAG = "DiabloWatchPair"
    const val PATH = "/diablo/pair"
    private val work = Executors.newSingleThreadExecutor { r -> Thread(r, "diablo-watch-pair").apply { isDaemon = true } }
  }
}
