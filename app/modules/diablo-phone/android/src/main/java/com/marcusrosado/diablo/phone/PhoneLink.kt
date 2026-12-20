package com.marcusrosado.diablo.phone

import android.content.Context
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors
import java.util.zip.GZIPOutputStream

/**
 * The phone's own line to the hub for trips, commands and the hook audit. The app hands it the
 * hubs and this device's token (configure). While the process lives it holds the hub's event
 * stream open and runs every phone_command the hub sends: claimed first, so only one phone runs
 * it, then fired as a plain intent, then answered with what happened.
 */
object PhoneLink {
  private const val TAG = "DiabloPhone"
  private const val PREFS = "diablo-phone"
  private const val PING_S = 60

  class Failure(message: String, val code: Int = 0) : Exception(message)

  private val work = Executors.newSingleThreadExecutor { r -> Thread(r, "diablo-phone-send").apply { isDaemon = true } }
  private val runs = Executors.newSingleThreadExecutor { r -> Thread(r, "diablo-phone-run").apply { isDaemon = true } }
  private val lock = Object()
  @Volatile private var listener: Thread? = null
  @Volatile private var app: Context? = null
  @Volatile var connected = false
    private set

  fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

  fun save(context: Context, hubs: List<String>, token: String?) {
    prefs(context).edit().putString("hubs", JSONArray(hubs).toString()).putString("token", token).apply()
  }

  fun hubs(context: Context): List<String> {
    val raw = prefs(context).getString("hubs", null) ?: return emptyList()
    val list = JSONArray(raw)
    return (0 until list.length()).map { list.getString(it).trimEnd('/') }.filter { it.isNotEmpty() }
  }

  internal fun token(context: Context): String? = prefs(context).getString("token", null)

  fun paired(context: Context) = token(context) != null && hubs(context).isNotEmpty()

  /** Holds the event stream open while paired. Safe to call from anywhere, any number of times. */
  fun start(context: Context) {
    app = context.applicationContext
    synchronized(lock) {
      if (listener?.isAlive == true) {
        lock.notifyAll()
        return
      }
      listener = Thread { listen() }.apply {
        name = "diablo-phone-events"
        isDaemon = true
        start()
      }
    }
  }

  private fun listen() {
    var wait = 2_000L
    while (true) {
      val context = app ?: return
      if (!paired(context)) {
        connected = false
        synchronized(lock) { lock.wait(60_000) }
        continue
      }
      for (hub in hubs(context)) {
        try {
          stream(context, hub)
          wait = 2_000L
        } catch (e: Exception) {
          Log.i(TAG, "event stream from $hub ended: ${e.message}")
        } finally {
          connected = false
        }
      }
      synchronized(lock) { lock.wait(wait) }
      wait = (wait * 2).coerceAtMost(60_000L)
    }
  }

  private fun stream(context: Context, hub: String) {
    val token = token(context) ?: return
    val conn = URL("$hub/v1/events?ping=$PING_S").openConnection() as HttpURLConnection
    conn.connectTimeout = 5_000
    conn.readTimeout = (PING_S + 30) * 1000
    conn.setRequestProperty("X-Diablo-Token", token)
    conn.setRequestProperty("Accept", "text/event-stream")
    try {
      if (conn.responseCode !in 200..299) throw Failure("the hub answered ${conn.responseCode}", conn.responseCode)
      connected = true
      runs.execute { catchUp(context) }
      BufferedReader(InputStreamReader(conn.inputStream, Charsets.UTF_8)).use { reader ->
        val data = StringBuilder()
        while (true) {
          val line = reader.readLine() ?: break
          if (line.startsWith("data:")) {
            data.append(line.removePrefix("data:").trimStart())
          } else if (line.isEmpty() && data.isNotEmpty()) {
            val raw = data.toString()
            data.setLength(0)
            onEvent(context, raw)
          }
        }
      }
    } finally {
      conn.disconnect()
    }
  }

  private fun onEvent(context: Context, raw: String) {
    val event = try {
      JSONObject(raw)
    } catch (_: Exception) {
      return
    }
    if (event.optString("kind") == "question") {
      val question = event.optJSONObject("question") ?: return
      if (question.optString("state") !in listOf("pending", "superseded")) Reminders.drop(context, question.optString("id"))
      return
    }
    if (event.optString("kind") != "phone_command") return
    val id = event.optString("id").ifBlank { return }
    runs.execute { run(context, id) }
  }

  /** Commands sent while the stream was down and still waiting. */
  private fun catchUp(context: Context) {
    try {
      Reminders.prune(context)
    } catch (e: Exception) {
      Log.i(TAG, "reminder notifications not checked: ${e.message}")
    }
    try {
      val out = JSONObject(request(context, "GET", "/v1/phone/commands"))
      val list = out.optJSONArray("commands") ?: return
      for (i in 0 until list.length()) {
        val id = list.optJSONObject(i)?.optString("id")?.ifBlank { null } ?: continue
        run(context, id)
      }
    } catch (e: Exception) {
      Log.i(TAG, "no waiting commands read: ${e.message}")
    }
  }

  private val done = LinkedHashSet<String>()

  private fun settled(id: String) = synchronized(done) {
    done.add(id)
    if (done.size > 200) done.remove(done.first())
  }

  /** Runs one command once. A claim lost to the network is left for the next catch up to try again. */
  private fun run(context: Context, id: String) {
    if (synchronized(done) { id in done }) return
    val spec = try {
      JSONObject(request(context, "POST", "/v1/phone/commands/$id/claim", "{}")).optJSONObject("spec")
    } catch (e: Failure) {
      settled(id)
      return
    } catch (e: Exception) {
      Log.i(TAG, "could not claim $id: ${e.message}")
      return
    }
    settled(id)
    if (spec == null) return
    val outcome = try {
      Intents.fire(context, spec)
    } catch (e: Exception) {
      Intents.Outcome(false, e.message ?: e.javaClass.simpleName)
    }
    try {
      request(context, "POST", "/v1/phone/commands/$id/result", JSONObject().put("ok", outcome.ok).put("detail", outcome.detail).toString())
    } catch (e: Exception) {
      Log.i(TAG, "could not answer $id: ${e.message}")
    }
  }

  /** Sends on the send thread and forgets: trips, the audit. */
  fun later(block: () -> Unit) {
    work.execute {
      try {
        block()
      } catch (e: Exception) {
        Log.i(TAG, "send failed: ${e.message}")
      }
    }
  }

  /** One request to the first hub that answers. Blocks: call it off the main thread. */
  fun request(context: Context, method: String, path: String, body: String? = null, gzip: Boolean = false, readMs: Int = 15_000): String {
    val token = token(context) ?: throw Failure("not paired")
    val list = hubs(context).ifEmpty { throw Failure("no hub") }
    val data = body?.toByteArray()?.let { if (gzip) gzipped(it) else it }
    var last: Exception? = null
    for (hub in list) {
      val conn = URL(hub + path).openConnection() as HttpURLConnection
      try {
        conn.requestMethod = method
        conn.connectTimeout = 4_000
        conn.readTimeout = readMs
        conn.setRequestProperty("X-Diablo-Token", token)
        if (data != null) {
          conn.doOutput = true
          conn.setRequestProperty("Content-Type", "application/json")
          if (gzip) conn.setRequestProperty("Content-Encoding", "gzip")
          conn.setFixedLengthStreamingMode(data.size)
          conn.outputStream.use { it.write(data) }
        }
        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val text = stream?.use { s -> ByteArrayOutputStream().also { s.copyTo(it) }.toString("UTF-8") } ?: ""
        if (code in 400..499) throw Failure("the hub answered $code", code)
        if (code !in 200..299) throw IOException("the hub answered $code")
        return text
      } catch (e: Failure) {
        throw e
      } catch (e: IOException) {
        last = e
      } finally {
        conn.disconnect()
      }
    }
    throw last ?: Failure("no hub answered")
  }

  private fun gzipped(data: ByteArray): ByteArray {
    val out = ByteArrayOutputStream()
    GZIPOutputStream(out).use { it.write(data) }
    return out.toByteArray()
  }
}
