package com.marcusrosado.diablo.watch

import android.content.Context
import android.os.Build
import com.marcusrosado.diablo.wire.HubProof
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody
import okio.BufferedSink
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.SocketTimeoutException
import java.net.URLEncoder
import java.util.UUID
import java.util.concurrent.TimeUnit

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

    private class Body(private val data: ByteArray, private val type: String, private val sending: () -> Unit) : RequestBody() {
        override fun contentType() = type.toMediaType()
        override fun contentLength() = data.size.toLong()
        override fun writeTo(sink: BufferedSink) {
            sending()
            sink.write(data)
        }
    }

    private fun call(
        method: String,
        path: String,
        body: ByteArray? = null,
        type: String = "application/json",
        auth: Boolean = true,
        readMs: Int = 15_000,
        headers: Map<String, String> = emptyMap(),
        hubs: List<String> = store.hubs(),
        secret: String? = null,
        near: Boolean = false,
    ): ByteArray {
        val token = store.token
        if (auth && token == null) throw Unpaired()
        if (hubs.isEmpty()) throw Away()
        var last: Failure = Away()
        var busy = false
        val done = mutableSetOf<String>()
        for (route in net.routes(hubs).filter { !near || it.near }) {
            if (route.base in done) continue
            val url = (route.base + path).toHttpUrlOrNull() ?: continue
            var sent = false
            val answer = try {
                val ask = Request.Builder().url(url).method(method, body?.let { Body(it, type) { sent = true } })
                    .apply { if (auth) header(HubProof.TOKEN_HEADER, token!!) }
                    .apply { headers.forEach { (k, v) -> header(k, v) } }
                    .apply { secret?.let { tag(HubProof.Secret::class.java, HubProof.Secret(it)) } }
                    .build()
                net.client(route).newBuilder().readTimeout(readMs.toLong(), TimeUnit.MILLISECONDS).build()
                    .newCall(ask).execute().use { Answer(it.code, it.body?.bytes() ?: ByteArray(0)) }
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

    private fun json(method: String, path: String, body: JSONObject? = null, readMs: Int = 15_000, auth: Boolean = true, hubs: List<String> = store.hubs(), secret: String? = null, near: Boolean = false): JSONObject {
        val bytes = call(method, path, body?.toString()?.toByteArray(), readMs = readMs, auth = auth, hubs = hubs, secret = secret, near = near)
        val text = bytes.toString(Charsets.UTF_8)
        return if (text.isBlank()) JSONObject() else JSONObject(text)
    }

    /**
     * Pairs with a one-time code, the way every app does. host is a hub a pairing link named. secret goes
     * in place of the code when the hub made one, to a hub that shows it knows it. near: only over a route that is near.
     */
    fun pair(code: String, host: String?, secret: String? = null, near: Boolean = false) {
        val hubs = (listOfNotNull(host) + store.hubs()).distinct()
        val name = Build.MODEL.ifBlank { "Watch" }
        val out = json("POST", "/v1/pair", JSONObject().put("code", secret ?: code).put("name", name), auth = false, hubs = hubs, secret = secret, near = near)
        val token = out.optString("token").ifBlank { throw Refused(500, "no token") }
        if (secret != null) net.proof.keep(token)
        store.token = token
        store.deviceId = out.optJSONObject("device")?.optInt("id") ?: 0
        store.deviceName = out.optJSONObject("device")?.optString("name")?.ifBlank { null } ?: name
        store.pairedHub = host
    }

    /** A pairing request Marcus approves with one tap on his phone or desktop; match is the number the watch shows. */
    data class Ticket(val id: String, val match: String, val ttlS: Int)

    fun pairAsk(): Ticket {
        val name = Build.MODEL.ifBlank { "Watch" }
        val out = json("POST", "/v1/pair/ask", JSONObject().put("name", name), auth = false, near = true)
        val id = out.optString("id").ifBlank { throw Refused(500, "no request") }
        return Ticket(id, out.optString("match"), out.optInt("ttl", 600).coerceIn(30, 3_600))
    }

    /** Where a pairing request stands: waiting, approved (with its link), denied, expired or unknown. */
    fun pairAskState(id: String): Pair<String, String?> {
        val out = json("GET", "/v1/pair/ask/${enc(id)}", auth = false, near = true)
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

    /** One turn in the main conversation, from the watch. locked: whether the watch was locked when he said it, null for a typed line. */
    fun chat(text: String, spoken: Boolean, locked: Boolean? = null, clientId: String = newId()): Reply {
        val body = JSONObject()
            .put("text", text)
            .put("section", SECTION)
            .put("source", "phone")
            .put("client", "watch")
            .put("input", if (spoken) "voice" else "typed")
            .put("client_id", clientId)
        if (spoken) body.put("transcript", "hub")
        locked?.let { body.put("locked", it) }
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
        const val SLOW = "slow"
        const val DROPPED = "dropped"
        const val SECTION = "diablo"
        const val TURN_MS = 10 * 60_000
        const val SPEECH_CHARS = 3900
        fun newId() = "watch-" + UUID.randomUUID()
    }
}
