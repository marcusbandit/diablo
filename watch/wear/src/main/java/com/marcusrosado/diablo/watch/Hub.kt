package com.marcusrosado.diablo.watch

import android.content.Context
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.SocketTimeoutException
import java.net.URLEncoder
import java.util.UUID

/**
 * The hub's API as the watch uses it: the same calls and the same pairing as the phone app
 * (docs/api.md). Every call blocks, so run it off the main thread.
 */
class Hub(context: Context) {
    val store = Store(context)
    val net = Net(context)

    open class Failure(message: String) : Exception(message)
    class Unpaired : Failure("unpaired")
    class Away : Failure("away")
    class Refused(val status: Int, detail: String) : Failure(detail)

    private fun enc(value: String) = URLEncoder.encode(value, "UTF-8")

    private class Answer(val code: Int, val body: ByteArray)

    private fun call(
        method: String,
        path: String,
        body: ByteArray? = null,
        type: String = "application/json",
        auth: Boolean = true,
        readMs: Int = 15_000,
        headers: Map<String, String> = emptyMap(),
        hubs: List<String> = store.hubs(),
    ): ByteArray {
        val token = store.token
        if (auth && token == null) throw Unpaired()
        if (hubs.isEmpty()) throw Away()
        var last: Failure = Away()
        var busy = false
        val done = mutableSetOf<String>()
        for (route in net.routes(hubs)) {
            if (route.base in done) continue
            var sent = false
            val answer = try {
                val conn = net.open(route, path)
                try {
                    conn.requestMethod = method
                    conn.readTimeout = readMs
                    if (auth) conn.setRequestProperty(TOKEN_HEADER, token)
                    headers.forEach { (k, v) -> conn.setRequestProperty(k, v) }
                    if (body != null) {
                        conn.doOutput = true
                        conn.setRequestProperty("Content-Type", type)
                        conn.setFixedLengthStreamingMode(body.size)
                        conn.outputStream.use { it.write(body) }
                        sent = true
                    }
                    val code = conn.responseCode
                    val stream = if (code in 200..299) conn.inputStream else conn.errorStream
                    Answer(code, stream?.use { it.readBytes() } ?: ByteArray(0))
                } finally {
                    conn.disconnect()
                }
            } catch (e: SocketTimeoutException) {
                val connecting = e.message?.contains("connect", ignoreCase = true) == true
                net.forget(route)
                if (!connecting && body != null) throw Failure(SLOW)
                continue
            } catch (e: IOException) {
                net.forget(route)
                if (sent) throw Failure(DROPPED)
                continue
            }
            when {
                answer.code in 200..299 -> {
                    net.worked(route)
                    return answer.body
                }
                answer.code == 401 || answer.code == 403 -> {
                    if (!auth) throw Refused(answer.code, detail(answer.body) ?: "refused")
                    if (busy) throw last
                    throw Unpaired()
                }
                answer.code == 503 -> {
                    busy = true
                    done.add(route.base)
                    val why = detail(answer.body) ?: ""
                    last = if (why.contains("standby", ignoreCase = true)) Away() else Refused(503, why.ifBlank { "busy" })
                    continue
                }
                else -> {
                    net.worked(route)
                    throw Refused(answer.code, detail(answer.body) ?: "status ${answer.code}")
                }
            }
        }
        throw last
    }

    private fun detail(body: ByteArray): String? = try {
        JSONObject(body.toString(Charsets.UTF_8)).optString("detail").ifBlank { null }
    } catch (_: Exception) {
        null
    }

    private fun json(method: String, path: String, body: JSONObject? = null, readMs: Int = 15_000, auth: Boolean = true, hubs: List<String> = store.hubs()): JSONObject {
        val bytes = call(method, path, body?.toString()?.toByteArray(), readMs = readMs, auth = auth, hubs = hubs)
        val text = bytes.toString(Charsets.UTF_8)
        return if (text.isBlank()) JSONObject() else JSONObject(text)
    }

    /** Pairs with a one-time code, the way every app does. host is a hub a pairing link named. */
    fun pair(code: String, host: String?) {
        val hubs = (listOfNotNull(host) + store.hubs()).distinct()
        val name = Build.MODEL.ifBlank { "Watch" }
        val out = json("POST", "/v1/pair", JSONObject().put("code", code).put("name", name), auth = false, hubs = hubs)
        val token = out.optString("token").ifBlank { throw Refused(500, "no token") }
        store.token = token
        store.deviceId = out.optJSONObject("device")?.optInt("id") ?: 0
        store.deviceName = out.optJSONObject("device")?.optString("name")?.ifBlank { null } ?: name
        store.named = named(out).ifEmpty { if (host == null) hubs else emptyList() }
        store.pairedHub = host
    }

    fun learnHubs() {
        named(json("GET", "/v1/whoami")).takeIf { it.isNotEmpty() }?.let { store.named = it }
    }

    private fun named(out: JSONObject): List<String> {
        val list = out.optJSONArray("hubs") ?: return emptyList()
        return PairCode.hubs((0 until list.length()).map { list.optString(it) })
    }

    /** A pairing request Marcus approves with one tap on his phone or desktop; match is the number the watch shows. */
    data class Ticket(val id: String, val match: String, val ttlS: Int)

    fun pairAsk(): Ticket {
        val name = Build.MODEL.ifBlank { "Watch" }
        val out = json("POST", "/v1/pair/ask", JSONObject().put("name", name), auth = false)
        val id = out.optString("id").ifBlank { throw Refused(500, "no request") }
        return Ticket(id, out.optString("match"), out.optInt("ttl", 600).coerceIn(30, 3_600))
    }

    /** Where a pairing request stands: waiting, approved (with its link), denied, expired or unknown. */
    fun pairAskState(id: String): Pair<String, String?> {
        val out = json("GET", "/v1/pair/ask/${enc(id)}", auth = false)
        return out.optString("state", "unknown") to out.optString("link").ifBlank { null }
    }

    /** Revokes this watch on the hub, then forgets it here whatever the hub said. */
    fun unpair() {
        val id = store.deviceId
        try {
            if (id > 0) call("DELETE", "/v1/devices/$id")
        } catch (_: Failure) {
        } finally {
            store.forget()
            net.reset()
        }
    }

    fun messages(limit: Int = 30): List<Line> {
        val out = json("GET", "/v1/sections/$SECTION/messages?limit=$limit")
        return Line.list(out.optJSONArray("messages"))
    }

    fun questions(): List<Ask> {
        val out = json("GET", "/v1/questions")
        return Ask.questions(out.optJSONArray("questions"))
    }

    fun tasks(): List<Ask> {
        val out = json("GET", "/v1/tasks")
        return Ask.tasks(out.optJSONArray("tasks"))
    }

    fun reminders(): List<Reminder> {
        val out = json("GET", "/v1/reminders", readMs = 12_000)
        return Reminder.list(out.optJSONArray("reminders"))
    }

    /** One turn in the main conversation, from the watch. */
    fun chat(text: String, spoken: Boolean, clientId: String = newId()): Reply {
        val body = JSONObject()
            .put("text", text)
            .put("section", SECTION)
            .put("source", "phone")
            .put("client", "watch")
            .put("input", if (spoken) "voice" else "typed")
            .put("client_id", clientId)
        if (spoken) body.put("transcript", "hub")
        return Reply.from(json("POST", "/v1/chat", body, readMs = TURN_MS))
    }

    /** Answers a question card with option picks and his own words, and waits for the turn it starts. */
    fun answer(ask: Ask, picks: List<Int>, words: String): Reply {
        if (ask.task != null) {
            val labels = picks.mapNotNull { ask.options.getOrNull(it)?.label }
            val said = listOf(labels.joinToString(", "), words.trim()).filter { it.isNotEmpty() }.joinToString(". ")
            return chat("About \"${ask.task}\": $said", spoken = false)
        }
        val body = JSONObject()
            .put("choices", JSONArray(picks))
            .put("text", words)
            .put("source", "phone")
            .put("client_id", newId())
        return Reply.from(json("POST", "/v1/questions/${enc(ask.id)}/answer", body, readMs = TURN_MS))
    }

    /** A clip of his voice, as text. */
    fun transcribe(wav: ByteArray): String {
        val out = call(
            "POST", "/v1/stt", wav, type = "audio/wav", readMs = 60_000,
            headers = mapOf("X-Filename" to "watch.wav", "X-Stt-For" to "watch"),
        )
        return JSONObject(out.toString(Charsets.UTF_8)).optString("text").trim()
    }

    /** The reply in his own voice, as a wav. */
    fun speech(text: String, persona: String?): ByteArray {
        val body = JSONObject().put("text", text.take(SPEECH_CHARS))
        persona?.let { body.put("persona", it) }
        return call("POST", "/v1/speech", body.toString().toByteArray(), readMs = 60_000)
    }

    val route: String? get() = net.current?.via

    companion object {
        const val TOKEN_HEADER = "X-Diablo-Token"
        const val SLOW = "slow"
        const val DROPPED = "dropped"
        const val SECTION = "diablo"
        const val TURN_MS = 10 * 60_000
        const val SPEECH_CHARS = 3900
        fun newId() = "watch-" + UUID.randomUUID()
    }
}
