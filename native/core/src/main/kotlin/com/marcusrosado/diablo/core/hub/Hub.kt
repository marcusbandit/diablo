package com.marcusrosado.diablo.core.hub

import com.marcusrosado.diablo.core.json
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.parseJson
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import com.marcusrosado.diablo.core.words
import java.io.File
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import okhttp3.Call
import okhttp3.Callback
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response

class HubError(val status: Int, message: String) : IOException(message)

class Hub(
    val base: String,
    val token: String?,
    client: OkHttpClient = shared,
    private val io: CoroutineDispatcher = Dispatchers.IO,
) {
    private val http = client
    @Volatile var standby = false
        private set

    suspend fun ping(timeoutMs: Long = 6_000) {
        val health = call("GET", "/v1/health", auth = false, timeoutMs = timeoutMs)
        standby = health.text("role") == "standby"
    }

    suspend fun pair(code: String, name: String): Paired {
        val out = call("POST", "/v1/pair", jsonOf("code" to code, "name" to name), auth = false)
        val device = out.obj("device")
        val token = out.text("token")
        if (token.isEmpty()) throw HubError(500, "the hub sent no token")
        return Paired(token, device?.whole("id") ?: 0, device?.text("name").orEmpty().ifEmpty { name }, out.texts("hubs"))
    }

    suspend fun namedHubs(): List<String> = call("GET", "/v1/whoami").texts("hubs")

    suspend fun primary(): String? = call("GET", "/v1/standby/status", auth = false, timeoutMs = 6_000)["primary"].text

    suspend fun revokeDevice(id: Long) {
        call("DELETE", "/v1/devices/$id")
    }

    suspend fun sections(): List<Section> = decode(call("GET", "/v1/sections"), "sections")

    suspend fun messages(section: String, after: Long? = null, before: Long? = null, limit: Int = 200): List<Message> {
        val page = listOfNotNull("limit=$limit", after?.let { "after=$it" }, before?.let { "before=$it" }).joinToString("&")
        return decode(call("GET", "/v1/sections/${enc(section)}/messages?$page"), "messages")
    }

    suspend fun readMarks(): Map<String, Long> = call("GET", "/v1/read").obj("read").orEmpty().mapNotNull { (k, v) -> v.whole?.let { k to it } }.toMap()

    suspend fun markRead(section: String, id: Long): Long = call("POST", "/v1/read", jsonOf("section" to section, "id" to id)).whole("id") ?: 0

    suspend fun chat(section: String, text: String, clientId: String, attachments: List<String>, where: List<String>, replyTo: Long?, agent: String?, aloud: Boolean): ChatReply {
        val body = jsonOf(
            "text" to text, "section" to section, "source" to SOURCE, "client_id" to clientId,
            "attachments" to attachments.ifEmpty { null }, "where" to where.ifEmpty { null },
            "reply_to" to replyTo, "agent" to agent, "aloud" to if (aloud) true else null,
        )
        return ChatReply.from(call("POST", "/v1/chat", body, timeoutMs = LONG))
    }

    suspend fun stopTurn(section: String): Boolean = call("POST", "/v1/turns/stop", jsonOf("section" to section))["stopped"].words == "true"

    suspend fun questions(): List<Question> = call("GET", "/v1/questions").objects("questions").map(::Question)

    suspend fun answer(id: String, choices: List<Int>, text: String, always: Boolean, clientId: String, aloud: Boolean): ChatReply {
        val body = jsonOf("choices" to choices, "text" to text, "source" to SOURCE, "client_id" to clientId, "always" to if (always) true else null, "aloud" to if (aloud) true else null)
        return ChatReply.from(call("POST", "/v1/questions/${enc(id)}/answer", body, timeoutMs = LONG))
    }

    suspend fun tasks(): List<Task> = call("GET", "/v1/tasks").objects("tasks").map(::Task)

    suspend fun needs(): List<Need>? = orNull { call("GET", "/v1/needs").objects("needs").map(::Need) }

    suspend fun dismissTask(id: String) {
        call("POST", "/v1/tasks/${enc(id)}/dismiss")
    }

    suspend fun busy(): List<BusyTurn> = call("GET", "/v1/busy").objects("turns").map(BusyTurn::from)

    suspend fun turns(): List<LiveTurn> = orNull { call("GET", "/v1/turns").objects("turns").map(LiveTurn::from) }.orEmpty()

    suspend fun reminders(): List<Reminder> = call("GET", "/v1/reminders").objects("reminders").map(Reminder::from)

    suspend fun act(act: JsonObject, section: String, timeoutMs: Long = 10_000): ActResult {
        val out = call("POST", "/v1/act", JsonObject(act + jsonOf("section" to section)), timeoutMs = timeoutMs)
        return ActResult(out.text("message"), out.obj("panel")?.objects("objects"), out.obj("chat")?.let(ChatLine::from))
    }

    suspend fun get(path: String, timeoutMs: Long = 10_000): JsonObject = call("GET", path, timeoutMs = timeoutMs)

    suspend fun send(method: String, path: String, body: JsonObject = JsonObject(emptyMap()), timeoutMs: Long = 10_000): JsonObject = call(method, path, body, timeoutMs = timeoutMs)

    suspend fun upload(name: String, type: String, file: File): Attached =
        json.decodeFromJsonElement(Attached.serializer(), request("POST", "/v1/files?name=${enc(name)}", file.asRequestBody(type.ifEmpty { "application/octet-stream" }.toMediaTypeOrNull()), timeoutMs = UPLOAD))

    suspend fun bytes(path: String, body: JsonObject? = null, timeoutMs: Long = 60_000): ByteArray =
        execute(if (body == null) "GET" else "POST", path, body?.toString()?.toRequestBody(JSON), true, timeoutMs)

    suspend fun download(fileId: String, to: File) {
        val data = bytes("/v1/files/${enc(fileId)}", timeoutMs = UPLOAD)
        withContext(io) {
            to.parentFile?.mkdirs()
            val part = File(to.path + ".part")
            part.writeBytes(data)
            part.renameTo(to)
        }
    }

    suspend fun events(pingS: Int, onAlive: () -> Unit = {}, words: Boolean = true, onOpen: () -> Unit = {}, onEvent: suspend (JsonObject) -> Unit) {
        val request = Request.Builder().url("$base/v1/events?ping=$pingS${if (words) "&text=1" else ""}").apply { token?.let { header(TOKEN_HEADER, it) } }.build()
        val call = http.newBuilder().readTimeout(pingS * 2_500L, TimeUnit.MILLISECONDS).callTimeout(0, TimeUnit.MILLISECONDS).build().newCall(request)
        val response = await(call)
        val turn = Any()
        try {
            if (!response.isSuccessful) throw HubError(response.code, "events ${response.code}")
            val source = response.body?.source() ?: return
            onOpen()
            while (true) {
                currentCoroutineContext().ensureActive()
                val line = line(call) { synchronized(turn) { source.readUtf8Line() } } ?: return
                onAlive()
                if (!line.startsWith("data:")) continue
                val event = parseJson(line.substring(5).trim()).obj ?: continue
                if (event["kind"].text != null) onEvent(event)
            }
        } finally {
            call.cancel()
            streams.execute { synchronized(turn) { runCatching { response.close() } } }
        }
    }

    private suspend fun line(call: Call, read: () -> String?): String? = suspendCancellableCoroutine { cont ->
        cont.invokeOnCancellation { call.cancel() }
        streams.execute {
            try {
                val got = read()
                if (cont.isActive) cont.resume(got)
            } catch (e: IOException) {
                if (cont.isActive) cont.resumeWithException(HubError(0, "the event stream broke"))
            }
        }
    }

    private suspend fun call(method: String, path: String, body: JsonObject? = null, auth: Boolean = true, timeoutMs: Long = 10_000): JsonObject =
        request(method, path, body?.toString()?.toRequestBody(JSON), auth, timeoutMs)

    private suspend fun request(method: String, path: String, body: RequestBody?, auth: Boolean = true, timeoutMs: Long): JsonObject {
        val said = execute(method, path, body, auth, timeoutMs).toString(Charsets.UTF_8)
        if (said.isBlank()) return JsonObject(emptyMap())
        return parseJson(said).obj ?: throw HubError(200, "the hub sent something that is not JSON")
    }

    private suspend fun execute(method: String, path: String, body: RequestBody?, auth: Boolean, timeoutMs: Long): ByteArray {
        val needs = method == "POST" || method == "PUT" || method == "PATCH"
        val request = Request.Builder().url(base + path)
            .method(method, body ?: if (needs) ByteArray(0).toRequestBody() else null)
            .apply { if (auth && token != null) header(TOKEN_HEADER, token) }
            .build()
        val call = http.newBuilder().readTimeout(timeoutMs, TimeUnit.MILLISECONDS).callTimeout(timeoutMs, TimeUnit.MILLISECONDS).build().newCall(request)
        val response = await(call)
        return withContext(io) {
            response.use {
                val bytes = try {
                    it.body?.bytes() ?: ByteArray(0)
                } catch (e: IOException) {
                    throw HubError(0, "the hub did not answer in time")
                }
                if (!it.isSuccessful) throw HubError(it.code, parseJson(bytes.toString(Charsets.UTF_8)).obj?.get("detail").text ?: "the hub answered ${it.code}")
                bytes
            }
        }
    }

    private suspend fun await(call: Call): Response = suspendCancellableCoroutine { cont ->
        cont.invokeOnCancellation { call.cancel() }
        call.enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) {
                if (cont.isActive) cont.resumeWithException(HubError(0, "cannot reach the hub"))
            }

            override fun onResponse(call: Call, response: Response) {
                if (cont.isActive) cont.resume(response) else response.close()
            }
        })
    }

    private suspend fun <T> orNull(ask: suspend () -> T): T? = try {
        ask()
    } catch (e: HubError) {
        if (e.status == 404) null else throw e
    }

    private inline fun <reified T> decode(from: JsonObject, key: String): List<T> =
        from[key].list.mapNotNull { e: JsonElement -> runCatching { json.decodeFromJsonElement(kotlinx.serialization.serializer<T>(), e) }.getOrNull() }

    companion object {
        const val TOKEN_HEADER = "X-Diablo-Token"
        const val SOURCE = "phone"
        const val LONG = 10 * 60_000L
        const val UPLOAD = 3 * 60_000L
        private val JSON = "application/json".toMediaTypeOrNull()
        private val streams = java.util.concurrent.Executors.newCachedThreadPool { r -> Thread(r, "hub-events").apply { isDaemon = true } }

        fun enc(value: String): String = URLEncoder.encode(value, "UTF-8").replace("+", "%20")

        val shared: OkHttpClient by lazy {
            OkHttpClient.Builder().connectTimeout(4, TimeUnit.SECONDS).writeTimeout(60, TimeUnit.SECONDS)
                .dispatcher(okhttp3.Dispatcher().apply { maxRequestsPerHost = 24 }).build()
        }
    }
}
