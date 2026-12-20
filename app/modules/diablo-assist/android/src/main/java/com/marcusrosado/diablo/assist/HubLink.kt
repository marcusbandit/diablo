package com.marcusrosado.diablo.assist

import android.content.Context
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.SocketTimeoutException
import java.net.URL
import java.net.URLEncoder
import java.util.UUID

/**
 * The assistant's own line to the hub. The app hands it the hubs and this device's token
 * (configure), kept in the app's private preferences, so a session can talk while the app is
 * closed. Every call tries the hubs in order: the Pi, then the standby.
 */
object HubLink {
  private const val PREFS = "diablo-assist"
  const val SECTION = "diablo"

  open class Failure(message: String) : Exception(message)

  /** No hub can take it yet: down, restarting, a standby that takes no turns, or the same line still running. */
  class Wait(message: String) : Failure(message)

  private val WAIT_CODES = setOf(409, 429, 502, 503, 504)

  fun save(context: Context, hubs: List<String>, token: String?) {
    context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
      .putString("hubs", JSONArray(hubs).toString())
      .putString("token", token)
      .apply()
  }

  private fun hubs(context: Context): List<String> {
    val raw = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("hubs", null) ?: return emptyList()
    val list = JSONArray(raw)
    return (0 until list.length()).map { list.getString(it).trimEnd('/') }.filter { it.isNotEmpty() }
  }

  private fun token(context: Context): String? =
    context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("token", null)

  fun paired(context: Context) = token(context) != null && hubs(context).isNotEmpty()

  @Volatile private var placeSection: String? = null
  @Volatile private var placeParts: List<String> = emptyList()

  /** The section and the place in the app he speaks from, while the app is in front; null clears it. */
  fun where(section: String?, parts: List<String>) {
    placeSection = section?.ifBlank { null }
    placeParts = if (placeSection == null) emptyList() else parts.filter { it.isNotBlank() }.take(6)
  }

  /**
   * His answer, whether it waits on Marcus (a question card he asked, or a line ending in a
   * question), and who gave it: "diablo" or "milim".
   */
  /** quiet: he only said a practice line to himself, so nothing is said and he is heard again. question: the practice question it leaves open. */
  data class Reply(val text: String, val asks: Boolean, val persona: String? = null, val quiet: Boolean = false, val id: Long? = null, val question: Question? = null)

  /**
   * One line he said, fixed when he said it: its client id stays the same on every try, so the
   * hub runs it once however often it is sent. persona is the name he was called by, when a wake
   * word opened it. timed goes along with an answer in practice, for the hub's log.
   */
  data class Line(
    val clientId: String,
    val text: String,
    val persona: String?,
    val section: String,
    val where: List<String>,
    val created: Long,
    val heardBy: String? = null,
    val timed: Timed? = null,
  ) {
    fun json(): JSONObject = JSONObject()
      .put("client_id", clientId)
      .put("text", text)
      .put("persona", persona ?: JSONObject.NULL)
      .put("section", section)
      .put("where", JSONArray(where))
      .put("created", created)
      .put("heard_by", heardBy ?: JSONObject.NULL)

    companion object {
      fun from(o: JSONObject): Line? {
        val id = o.optString("client_id").ifBlank { return null }
        val list = o.optJSONArray("where") ?: JSONArray()
        return Line(
          id,
          o.optString("text"),
          if (o.isNull("persona")) null else o.optString("persona").ifBlank { null },
          o.optString("section").ifBlank { SECTION },
          (0 until list.length()).map { list.optString(it) },
          o.optLong("created"),
          if (o.isNull("heard_by")) null else o.optString("heard_by").ifBlank { null },
        )
      }
    }
  }

  /** What heard a spoken line, as the hub's origin record names it (docs/api.md, "Where a line came from"). */
  const val HEARD_BY_HUB = "hub"
  const val HEARD_BY_DEVICE = "device"

  fun line(text: String, persona: String?, heardBy: String? = null, timed: Timed? = null) =
    Line("assist-" + UUID.randomUUID(), text, persona, placeSection ?: SECTION, placeParts, System.currentTimeMillis(), heardBy, timed)

  private val heldLock = Any()

  /** Lines on their way, kept on disk so one sent while the hub restarts still goes after the app was closed. */
  fun held(context: Context): List<Line> = synchronized(heldLock) {
    val raw = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("held", null) ?: return emptyList()
    val list = try {
      JSONArray(raw)
    } catch (_: Exception) {
      JSONArray()
    }
    (0 until list.length()).mapNotNull { i -> list.optJSONObject(i)?.let { Line.from(it) } }
  }

  private fun keep(context: Context, lines: List<Line>) {
    val list = JSONArray()
    lines.forEach { list.put(it.json()) }
    context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("held", list.toString()).apply()
  }

  fun hold(context: Context, line: Line) = synchronized(heldLock) {
    keep(context, held(context).filter { it.clientId != line.clientId } + line)
  }

  fun release(context: Context, clientId: String) = synchronized(heldLock) {
    keep(context, held(context).filter { it.clientId != clientId })
  }

  /** One turn in the main conversation. Returns the reply. Blocks: call it off the main thread. */
  fun chat(context: Context, line: Line, screen: ScreenRead?): Reply {
    val body = JSONObject()
      .put("text", line.text)
      .put("source", "phone")
      .put("client", "assist")
      .put("input", if (line.heardBy != null) "voice" else "typed")
      .put("section", line.section)
      .put("client_id", line.clientId)
    line.persona?.let { body.put("persona", it) }
    line.heardBy?.let { body.put("transcript", it) }
    line.timed?.let { body.put("spoken", it.json(System.currentTimeMillis())) }
    if (line.where.isNotEmpty()) body.put("where", JSONArray(line.where))
    screen?.let {
      if (it.lines.isNotEmpty()) body.put("context", JSONArray(it.lines))
      it.jpeg?.let { shot ->
        body.put("images", JSONArray().put(JSONObject().put("data", shot).put("media_type", "image/jpeg")))
      }
    }
    val out = JSONObject(post(context, "/v1/chat", "application/json", body.toString().toByteArray(), readMs = 10 * 60_000))
    val reply = out.optString("reply", "")
    val who = out.optString("persona", "").ifBlank { null }
    val coach = out.optJSONObject("coach")
    val practising = coach?.optString("status") == "asking"
    val asks = practising || asksQuestion(out.optJSONArray("objects")) || reply.trimEnd().endsWith("?")
    return Reply(reply, asks, who, quiet = practising && out.optBoolean("quiet"), id = out.optLong("id").takeIf { it > 0 }, question = Question.from(coach))
  }

  private fun asksQuestion(objects: JSONArray?): Boolean {
    if (objects == null) return false
    for (i in 0 until objects.length()) {
      val o = objects.optJSONObject(i) ?: continue
      if (o.optString("kind") == "question" && o.optString("state", "pending") == "pending") return true
    }
    return false
  }

  /**
   * The reply in his own voice, the one the hub and the desk speak with, as a wav. message is the
   * reply's id, so the hub adds the expression cues it was written with. felt takes what the face shows
   * through it: where in the clip each feeling starts, from 0 to 1.
   */
  fun speech(context: Context, text: String, persona: String? = null, readMs: Int = 60_000, message: Long? = null, felt: (List<Pair<Float, String>>) -> Unit = {}): ByteArray {
    val body = JSONObject().put("text", text).apply {
      persona?.let { put("persona", it) }
      message?.let { put("message", it) }
    }.toString().toByteArray()
    return postBytes(context, "/v1/speech", "application/json", body, readMs = readMs, retrySlow = false) { header -> felt(feelings(header("X-Face-Feelings"))) }
  }

  private fun feelings(header: String?): List<Pair<Float, String>> = try {
    JSONArray(header ?: "[]").let { all -> (0 until all.length()).map { all.getJSONArray(it).let { one -> one.getDouble(0).toFloat() to one.getString(1) } } }
  } catch (_: JSONException) {
    emptyList()
  }

  /** What a line Marcus said stirs in the one he said it to, for the face while it thinks, or empty. Blocks. */
  fun feeling(context: Context, text: String, persona: String): String {
    val body = JSONObject().put("text", text).put("persona", persona).toString().toByteArray()
    return JSONObject(post(context, "/v1/feeling", "application/json", body, readMs = 4_000, retrySlow = false)).optString("feeling", "")
  }

  /** What to say for a reply too long to read out, or empty when the hub has nothing. Blocks. */
  fun sumUp(context: Context, text: String, persona: String?): String {
    val body = JSONObject().put("text", text).put("place", "phone").apply { persona?.let { put("persona", it) } }
    return JSONObject(post(context, "/v1/voice/sum-up", "application/json", body.toString().toByteArray(), readMs = 25_000, retrySlow = false)).optString("say", "").trim()
  }

  /** How much of a reply was played here: all, part, short, cut or none, and the words heard. Blocks. */
  fun played(context: Context, message: Long, state: String, said: String) {
    val body = JSONObject().put("message", message.toString()).put("state", state).put("over", state == "all")
      .put("said", JSONArray().apply { if (said.isNotEmpty()) put(said) })
    post(context, "/v1/voice/place", "application/json", body.toString().toByteArray(), readMs = 8_000)
  }

  /** A clip transcribed by the hub's speech to text, in the order the hub keeps for phones. question is the practice question it answers. */
  fun transcribe(context: Context, wav: ByteArray, question: Question? = null): Read =
    read(post(context, "/v1/stt", "audio/wav", wav, readMs = 60_000 + wav.size / 32, extra = clipHeaders(question), retrySlow = false))

  /**
   * What he said so far of an answer in practice, or null when the hub's own speech to text is away. Asks the
   * first hub only, and not for long: whatever comes of it, the whole clip can still go. Blocks.
   */
  fun readEarly(context: Context, wav: ByteArray, question: Question): Read? {
    val out = post(context, "/v1/stt", "audio/wav", wav, readMs = EARLY_MS, extra = clipHeaders(question) + ("X-Stt-Early" to "1"), retrySlow = false, only = 1)
    return if (JSONObject(out).optBoolean("early", true)) read(out) else null
  }

  private const val EARLY_MS = 4_000

  private fun clipHeaders(question: Question?) =
    mapOf("X-Filename" to "phone.wav", "X-Stt-For" to "phone") + (question?.let { mapOf("X-Practice" to it.id) } ?: emptyMap())

  private fun read(raw: String): Read = JSONObject(raw).let { out ->
    Read(out.optString("text", "").trim(), out.optString("backend", ""), out.optString("settled", "").isNotEmpty(), out.optInt("quiet_ms", 0))
  }

  /** An answer in practice is about to be said: the hub's speech to text loads its model. Blocks. */
  fun warm(context: Context) {
    post(context, "/v1/stt/warm", "application/json", "{}".toByteArray(), readMs = EARLY_MS, retrySlow = false, only = 1)
  }

  /** The recording of an answer the phone had to write down itself, for the look at how he says it. Blocks. */
  fun recording(context: Context, text: String, wav: ByteArray) {
    post(context, "/v1/coach/voice", "audio/wav", wav, readMs = 20_000, extra = mapOf("X-Text" to URLEncoder.encode(text, "UTF-8").replace("+", "%20")), retrySlow = false, only = 1)
  }

  /** Words speech to text gets wrong: the right forms to listen for, and the fix for what was heard. */
  class Words(private val rules: List<Pair<String, List<Regex>>>) {
    val rights get() = rules.map { it.first }

    fun fix(text: String): String = rules.fold(text) { line, (right, wrongs) ->
      wrongs.fold(line) { out, wrong -> wrong.replace(out) { m -> cased(out, m, right) } }
    }

    private fun cased(text: String, m: MatchResult, right: String): String {
      if (text.regionMatches(m.range.first, right, 0, right.length, ignoreCase = true)) return m.value
      val first = right.split(' ').first()
      return if (m.value.firstOrNull()?.isUpperCase() == true && first == first.lowercase()) right.replaceFirstChar { it.uppercase() } else right
    }
  }

  @Volatile private var cached: Pair<String, Words>? = null

  fun words(context: Context): Words {
    val raw = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("words", null) ?: "[]"
    cached?.let { if (it.first == raw) return it.second }
    val list = try {
      JSONArray(raw)
    } catch (_: Exception) {
      JSONArray()
    }
    val rules = (0 until list.length()).mapNotNull { i ->
      val o = list.optJSONObject(i) ?: return@mapNotNull null
      val right = o.optString("right").trim()
      val wrong = o.optJSONArray("wrong") ?: return@mapNotNull null
      val forms = (0 until wrong.length()).map { wrong.optString(it).trim() }.filter { it.isNotEmpty() }
        .sortedByDescending { it.length }
        .map { form -> Regex("(?<!\\w)" + form.split(Regex("\\s+")).joinToString("\\s+") { Regex.escape(it) } + "(?!\\w)", RegexOption.IGNORE_CASE) }
      if (right.isEmpty() || forms.isEmpty()) null else right to forms
    }
    return Words(rules).also { cached = raw to it }
  }

  /** Asks the hub for the words again and keeps them for the sessions that hear without it. Blocks. */
  fun fetchWords(context: Context) {
    val out = JSONObject(get(context, "/v1/hearing"))
    val list = out.optJSONArray("words") ?: return
    context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("words", list.toString()).apply()
  }

  private fun get(context: Context, path: String): String = getBytes(context, path).toString(Charsets.UTF_8)

  /** A GET on the first hub that answers. Blocks: call it off the main thread. */
  fun getBytes(context: Context, path: String, readMs: Int = 8000): ByteArray {
    val token = token(context) ?: throw Failure("Pair me in the app first, sir.")
    var last: Exception? = null
    for (base in hubs(context)) {
      val conn = (URL(base + path).openConnection() as HttpURLConnection)
      try {
        conn.connectTimeout = 4000
        conn.readTimeout = readMs
        conn.setRequestProperty("X-Diablo-Token", token)
        if (conn.responseCode !in 200..299) throw Failure("The hub answered ${conn.responseCode}.")
        return conn.inputStream.use { it.readBytes() }
      } catch (e: IOException) {
        last = e
      } finally {
        conn.disconnect()
      }
    }
    throw Failure(if (last != null) "I cannot reach the hub right now." else "No hub answered.")
  }

  private fun post(
    context: Context,
    path: String,
    type: String,
    data: ByteArray,
    readMs: Int,
    extra: Map<String, String> = emptyMap(),
    retrySlow: Boolean = true,
    only: Int = Int.MAX_VALUE,
  ): String = postBytes(context, path, type, data, readMs, extra, retrySlow, only).toString(Charsets.UTF_8)

  private fun postBytes(
    context: Context,
    path: String,
    type: String,
    data: ByteArray,
    readMs: Int,
    extra: Map<String, String> = emptyMap(),
    retrySlow: Boolean = true,
    only: Int = Int.MAX_VALUE,
    answered: ((String) -> String?) -> Unit = {},
  ): ByteArray {
    val token = token(context) ?: throw Failure("Pair me in the app first, sir.")
    val bases = hubs(context).take(only)
    if (bases.isEmpty()) throw Failure("Pair me in the app first, sir.")
    var last: Exception? = null
    for (base in bases) {
      val conn = (URL(base + path).openConnection() as HttpURLConnection)
      try {
        conn.requestMethod = "POST"
        conn.connectTimeout = 4000
        conn.readTimeout = readMs
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", type)
        conn.setRequestProperty("X-Diablo-Token", token)
        extra.forEach { (k, v) -> conn.setRequestProperty(k, v) }
        conn.outputStream.use { it.write(data) }
        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val bytes = stream?.use { s -> ByteArrayOutputStream().also { s.copyTo(it) }.toByteArray() } ?: ByteArray(0)
        if (code == 403) throw Failure("The hub no longer knows this phone. Pair me again in the app.")
        // 409 is this hub still running the same line: only it may answer it, so no other hub is asked.
        if (code == 409) throw Wait("I cannot reach the hub right now.")
        if (code == 502 && bytes.toString(Charsets.UTF_8).contains("the agent failed")) throw Failure("That failed, sir.")
        if (code in WAIT_CODES) {
          last = Wait("I cannot reach the hub right now.")
          continue
        }
        if (code !in 200..299) throw Failure("The hub answered $code.")
        answered(conn::getHeaderField)
        return bytes
      } catch (e: SocketTimeoutException) {
        // A hub that took the request but answered too slowly may still be doing it: asking the next would do it twice.
        val connecting = e.message?.contains("connect", ignoreCase = true) == true
        if (!retrySlow && !connecting) throw Failure("The hub took too long.")
        last = Wait("I cannot reach the hub right now.")
      } catch (e: IOException) {
        // This hub did not answer: try the next one.
        last = Wait("I cannot reach the hub right now.")
      } finally {
        conn.disconnect()
      }
    }
    throw last ?: Wait("No hub answered.")
  }
}
