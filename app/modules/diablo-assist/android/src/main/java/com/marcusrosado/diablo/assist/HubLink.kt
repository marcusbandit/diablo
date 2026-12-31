package com.marcusrosado.diablo.assist

import android.content.Context
import com.marcusrosado.diablo.wire.HubProof
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.URLEncoder
import java.util.UUID
import okhttp3.OkHttpClient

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
  open class Wait(message: String) : Failure(message)

  class Away(message: String) : Wait(message)

  /** The hub does not take it: an older one that does not know the way answers so. */
  class Unknown(val code: Int) : Failure("The hub answered $code.")

  /** The hub no longer has the screenshot the line named. */
  class NoPicture : Failure("The hub lost the screenshot.")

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

  /** The way to the hubs, for one line and all that belongs to it. */
  fun wire(context: Context): Wire = Wire(hubs(context), token(context) ?: throw Failure(Wire.UNPAIRED), client(context))

  @Volatile private var http: OkHttpClient? = null

  private fun client(context: Context): OkHttpClient = http ?: Wire.client(HubProof(File(context.applicationContext.filesDir, "hub-proof"))).also { http = it }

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
  data class Reply(
    val text: String,
    val asks: Boolean,
    val persona: String? = null,
    val quiet: Boolean = false,
    val id: Long? = null,
    val question: Question? = null,
    val expressive: String = "",
    /** What is left to say when its first sentences went out while it was written, and null when none did. */
    val rest: String? = null,
    val restExpressive: String = "",
    val timing: JSONObject? = null,
  ) {
    companion object {
      fun from(out: JSONObject): Reply {
        val reply = out.optString("reply", "")
        val coach = out.optJSONObject("coach")
        val practising = coach?.optString("status") == "asking"
        return Reply(
          reply,
          asks = practising || asksQuestion(out.optJSONArray("objects")) || reply.trimEnd().endsWith("?"),
          persona = out.optString("persona", "").ifBlank { null },
          quiet = practising && out.optBoolean("quiet"),
          id = out.optLong("id").takeIf { it > 0 },
          question = Question.from(coach),
          expressive = out.optString("expressive", ""),
          rest = if (out.optString("spoken_first", "").isEmpty()) null else out.optString("rest", ""),
          restExpressive = out.optString("rest_expressive", ""),
          timing = out.optJSONObject("timing"),
        )
      }
    }
  }

  /**
   * One line he said, fixed when he said it: its client id stays the same on every try, so the
   * hub runs it once however often it is sent. persona is the name he was called by, when a wake
   * word opened it. timed goes along with an answer in practice, for the hub's log. locked is whether
   * the phone was locked when he said it, and null for a typed line.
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
    val locked: Boolean? = null,
  ) {
    fun json(): JSONObject = JSONObject()
      .put("client_id", clientId)
      .put("text", text)
      .put("persona", persona ?: JSONObject.NULL)
      .put("section", section)
      .put("where", JSONArray(where))
      .put("created", created)
      .put("heard_by", heardBy ?: JSONObject.NULL)
      .apply { locked?.let { put("locked", it) } }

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
          locked = if (o.has("locked")) o.optBoolean("locked") else null,
        )
      }
    }
  }

  /** What heard a spoken line, as the hub's origin record names it (docs/api.md, "Where a line came from"). */
  const val HEARD_BY_HUB = "hub"
  const val HEARD_BY_DEVICE = "device"

  fun line(text: String, persona: String?, heardBy: String? = null, timed: Timed? = null, locked: Boolean? = null) =
    Line("assist-" + UUID.randomUUID(), text, persona, placeSection ?: SECTION, placeParts, System.currentTimeMillis(), heardBy, timed, locked)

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

  internal fun turn(line: Line, screen: ScreenRead?, base: String): JSONObject {
    val body = JSONObject()
      .put("text", line.text)
      .put("source", "phone")
      .put("client", "assist")
      .put("input", if (line.heardBy != null) "voice" else "typed")
      .put("section", line.section)
      .put("client_id", line.clientId)
    line.persona?.let { body.put("persona", it) }
    line.heardBy?.let { body.put("transcript", it) }
    line.locked?.let { body.put("locked", it) }
    line.timed?.let { body.put("spoken", it.json(System.currentTimeMillis())) }
    if (line.where.isNotEmpty()) body.put("where", JSONArray(line.where))
    screen?.let {
      if (it.lines.isNotEmpty()) body.put("context", JSONArray(it.lines))
      it.picture?.let { picture -> body.put("images", JSONArray().put(picture.json(base))) }
    }
    return body
  }

  /** One turn in the main conversation, its reply whole. Blocks. */
  fun chat(wire: Wire, line: Line): Reply =
    Reply.from(JSONObject(wire.post("/v1/chat", JSON, TURN_MS) { turn(line, null, it).toString().toByteArray() }.toString(Charsets.UTF_8)))

  /**
   * The same turn read while it is written: on gets every line before the last (docs/api.md, Chat). ahead is the hub
   * a head start goes to, which holds the turn back until settle(). Blocks until the reply is whole.
   */
  fun follow(wire: Wire, line: Line, screen: ScreenRead?, ahead: String? = null, grip: Wire.Grip? = null, on: (JSONObject) -> Unit): Reply {
    val ask = {
      wire.open("/v1/chat", JSON, TURN_MS, at = ahead, grip = grip) { base ->
        turn(line, screen, base).put("stream", true).apply { if (ahead != null) put("tentative", true) }.toString().toByteArray()
      }.use { Reply.from(Answer.lines(it.source, on)) }
    }
    return try {
      ask()
    } catch (_: NoPicture) {
      screen?.picture?.forget()
      ask()
    } catch (e: Wait) {
      if (grip?.gone == true) throw Failure("Let go.")
      // A hub that restarts loses the screenshot too, so the next try carries it along.
      screen?.picture?.forget()
      throw e
    }
  }

  /**
   * What becomes of a line sent ahead: kept with the words he ended on, or dropped. True when the hub goes on with it;
   * false sends it the ordinary way. Blocks.
   */
  fun settle(wire: Wire, base: String, line: Line, keep: Boolean, endedAgoMs: Long? = null): Boolean {
    val body = JSONObject().put("client_id", line.clientId).put("keep", keep)
    if (keep) body.put("text", line.text)
    endedAgoMs?.let { body.put("speech_end_ms_ago", it) }
    val out = wire.post("/v1/chat/settle", JSON, SETTLE_MS, retrySlow = false, at = base, unseen = false) { body.toString().toByteArray() }
    return JSONObject(out.toString(Charsets.UTF_8)).optString("state") == "kept"
  }

  /** What is known of a line sent ahead once he is done: the hub goes on with it, let it go, or nobody knows. */
  enum class Kept { YES, GONE, UNSURE }

  /**
   * Tells the hub that he is done with a line it already has, and what came of that. A keep whose answer was lost is asked
   * once more: the hub answers it the same way. After one, only YES is sure, since a hub that restarted in between says
   * gone of a line it may have run. The line then goes again under the id it has, never under a new one. Blocks.
   */
  fun kept(wire: Wire, base: String, line: Line, endedAt: Long): Kept {
    repeat(2) { lost ->
      try {
        if (settle(wire, base, line, keep = true, endedAgoMs = System.currentTimeMillis() - endedAt)) return Kept.YES
        return if (lost == 0) Kept.GONE else Kept.UNSURE
      } catch (_: Exception) {
        // Nobody knows whether the hub heard it.
      }
    }
    return Kept.UNSURE
  }

  private const val JSON = "application/json"
  private const val TURN_MS = 10 * 60_000
  private const val SETTLE_MS = 4_000
  private const val SAY_AGAIN_MS = 400L
  const val SAY_PATIENCE_MS = 20_000L

  private fun asksQuestion(objects: JSONArray?): Boolean {
    if (objects == null) return false
    for (i in 0 until objects.length()) {
      val o = objects.optJSONObject(i) ?: continue
      if (o.optString("kind") == "question" && o.optString("state", "pending") == "pending") return true
    }
    return false
  }

  /**
   * A line in his own voice, the one the hub and the desk speak with, into the sound while the hub makes it
   * (hub/speechframes.py). message is the reply's id and client the line it answers, for the cues it was written with
   * and what is kept of it. A hub from before that sends a wav, whole. The sound is finished whatever happens. Blocks.
   */
  fun speech(wire: Wire, piece: Lines.Piece, persona: String?, into: Sound, client: String? = null, readMs: Int = 60_000, grip: Wire.Grip? = null, patienceMs: Long = 0) {
    var whole = false
    try {
      val body = JSONObject().put("text", piece.text).apply {
        persona?.let { put("persona", it) }
        piece.message?.let { put("message", it) }
        client?.let { put("client_id", it) }
        if (piece.expressive.isNotEmpty()) put("expressive", piece.expressive)
      }.toString().toByteArray()
      val until = System.nanoTime() + patienceMs * 1_000_000
      while (true) {
        try {
          whole = said(wire, body, into, readMs, grip)
          return
        } catch (e: Exception) {
          val away = e is Away || e is IOException
          if (!away || into.size > 0 || grip?.gone == true || System.nanoTime() >= until) throw e
        }
        Thread.sleep(SAY_AGAIN_MS)
      }
    } finally {
      into.finish(whole)
    }
  }

  private fun said(wire: Wire, body: ByteArray, into: Sound, readMs: Int, grip: Wire.Grip?): Boolean = try {
    wire.open("/v1/speech/stream", JSON, readMs, retrySlow = false, grip = grip) { body }.use { Frames.into(it.source, into) }
  } catch (e: Unknown) {
    if (e.code != 404 && e.code != 405) throw e
    var felt = emptyList<Pair<Float, String>>()
    val wav = wire.post("/v1/speech", JSON, readMs, retrySlow = false, grip = grip, answered = { felt = feelings(it("X-Face-Feelings")) }) { body }
    into.felt = felt
    into.take(wav)
  }

  internal fun feelings(raw: String?): List<Pair<Float, String>> = try {
    JSONArray(raw ?: "[]").let { all -> (0 until all.length()).map { all.getJSONArray(it).let { one -> one.getDouble(0).toFloat() to one.getString(1) } } }
  } catch (_: JSONException) {
    emptyList()
  }

  /** What a line Marcus said stirs in the one he said it to, for the face while it thinks, or empty. Blocks. */
  fun feeling(wire: Wire, text: String, persona: String): String {
    val body = JSONObject().put("text", text).put("persona", persona)
    return wire.json("/v1/feeling", body, readMs = 4_000).optString("feeling", "")
  }

  /** What to say for a reply too long to read out, or empty when the hub has nothing. Blocks. */
  fun sumUp(wire: Wire, text: String, persona: String?): String {
    val body = JSONObject().put("text", text).put("place", "phone").apply { persona?.let { put("persona", it) } }
    return wire.json("/v1/voice/sum-up", body, readMs = 25_000).optString("say", "").trim()
  }

  private fun Wire.json(path: String, body: JSONObject, readMs: Int, retrySlow: Boolean = false, only: Int = Int.MAX_VALUE) =
    JSONObject(post(path, JSON, readMs, retrySlow = retrySlow, only = only) { body.toString().toByteArray() }.toString(Charsets.UTF_8))

  /** Where the time of one spoken turn went, for the hub's log (hub/voicetimes.py). Blocks. */
  fun timing(wire: Wire, points: Map<String, Long>, hub: JSONObject?, outcome: String) {
    val end = points["speech_end"] ?: return
    val at = JSONObject().apply { points.forEach { (name, ms) -> put(name, ms - end) } }
    wire.json("/v1/voice/timing", JSONObject().put("kind", "phone").put("points", at).put("outcome", outcome).put("hub", hub ?: JSONObject.NULL), readMs = 8_000)
  }

  /** How much of a reply was played here: all, part, short, cut or none, and the words heard. Blocks. */
  fun played(wire: Wire, message: Long, state: String, said: String) {
    val body = JSONObject().put("message", message.toString()).put("state", state).put("over", state == "all")
      .put("said", JSONArray().apply { if (said.isNotEmpty()) put(said) })
    wire.json("/v1/voice/place", body, readMs = 8_000, retrySlow = true)
  }

  /** What the hub takes: kinds are what a line may be sent as while he says it, none on a hub from before that. shortMs is the quiet that ends a short command. */
  class Opening(val kinds: Set<String>, val shortMs: Int?)

  /** He is about to speak: the hub's speech to text loads its model and says what it takes. Blocks. */
  fun warm(wire: Wire): Opening {
    val out = wire.json("/v1/stt/warm", JSONObject(), readMs = EARLY_MS, only = 1)
    val kinds = out.optJSONArray("lines") ?: JSONArray()
    return Opening((0 until kinds.length()).map { kinds.optString(it) }.toSet(), out.optInt("short_ms").takeIf { it > 0 })
  }

  /** Whether the hub takes a line before he is surely done with it. Blocks. */
  fun takesAhead(wire: Wire): Boolean =
    JSONObject(wire.get("/v1/health", readMs = EARLY_MS, only = 1).toString(Charsets.UTF_8)).optBoolean("tentative")

  /** A piece of a line, and with read what the hub hears in all of it so far (Upload). Blocks. */
  fun piece(wire: Wire, name: String, kind: String, at: Int, data: ByteArray, read: String, question: Question?): Upload.Answer {
    val extra = clipHeaders(question) - "X-Filename" + mapOf("X-Stt-At" to "$at", "X-Stt-Kind" to kind) + if (read.isEmpty()) emptyMap() else mapOf("X-Stt-Read" to read)
    val readMs = if (read == "last") 60_000 else EARLY_MS
    val out = JSONObject(wire.post("/v1/stt/line/$name", "application/octet-stream", readMs, extra, retrySlow = false, only = 1) { data }.toString(Charsets.UTF_8))
    val missing = out.optBoolean("missing")
    return Upload.Answer(out.optInt("have"), missing, if (read.isEmpty() || missing || !out.optBoolean("early", true)) null else read(out))
  }

  /** A clip transcribed by the hub's speech to text, in the order the hub keeps for phones. question is the practice question it answers. Blocks. */
  fun transcribe(wire: Wire, wav: ByteArray, question: Question? = null): Read =
    read(JSONObject(wire.post("/v1/stt", "audio/wav", 60_000 + wav.size / 32, clipHeaders(question), retrySlow = false) { wav }.toString(Charsets.UTF_8)))

  /**
   * What he said so far, or null when the hub's own speech to text is away. Asks the first hub only, and not for
   * long: whatever comes of it, the whole clip can still go. Blocks.
   */
  fun readEarly(wire: Wire, wav: ByteArray, question: Question): Read? {
    val out = JSONObject(wire.post("/v1/stt", "audio/wav", EARLY_MS, clipHeaders(question) + ("X-Stt-Early" to "1"), retrySlow = false, only = 1) { wav }.toString(Charsets.UTF_8))
    return if (out.optBoolean("early", true)) read(out) else null
  }

  private const val EARLY_MS = 4_000

  private fun clipHeaders(question: Question?) =
    mapOf("X-Filename" to "phone.wav", "X-Stt-For" to "phone") + (question?.let { mapOf("X-Practice" to it.id) } ?: emptyMap())

  private fun read(out: JSONObject) =
    Read(out.optString("text", "").trim(), out.optString("backend", ""), out.optString("settled", "").isNotEmpty(), out.optInt("quiet_ms", 0))

  /** The recording of an answer the phone had to write down itself, for the look at how he says it. Blocks. */
  fun recording(wire: Wire, text: String, wav: ByteArray) {
    wire.post("/v1/coach/voice", "audio/wav", 20_000, mapOf("X-Text" to URLEncoder.encode(text, "UTF-8").replace("+", "%20")), retrySlow = false, only = 1) { wav }
  }

  /** The screenshot of a line's session, ahead of the line: the name the hub keeps it under for a while. Blocks. */
  fun picture(wire: Wire, base: String, data: ByteArray, type: String): String =
    JSONObject(wire.post("/v1/chat/picture", type, 20_000, retrySlow = false, at = base) { data }.toString(Charsets.UTF_8)).getString("ref")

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
    val out = JSONObject(getBytes(context, "/v1/hearing").toString(Charsets.UTF_8))
    val list = out.optJSONArray("words") ?: return
    context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("words", list.toString()).apply()
  }

  /** A GET on the first hub that answers. Blocks: call it off the main thread. */
  fun getBytes(context: Context, path: String, readMs: Int = 8_000): ByteArray = wire(context).get(path, readMs)
}
