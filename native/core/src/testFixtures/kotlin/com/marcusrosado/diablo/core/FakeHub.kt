package com.marcusrosado.diablo.core

import com.marcusrosado.diablo.wire.HubProof
import com.sun.net.httpserver.HttpExchange
import com.sun.net.httpserver.HttpServer
import java.io.OutputStream
import java.net.InetSocketAddress
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicLong
import kotlinx.serialization.json.JsonObject

class FakeHub(var role: String = "primary") : AutoCloseable {
    data class Asked(val method: String, val path: String, val body: JsonObject)

    private val pool = Executors.newCachedThreadPool { r -> Thread(r).apply { isDaemon = true } }
    private var server = open(0)
    val port = server.address.port
    val base = "http://127.0.0.1:$port"
    var token = "token-1"
    @Volatile var knows = true
    var code = "ABCD-EFGH"
    var hubs: List<String> = listOf(base)
    var hold: CountDownLatch? = null
    var slow: CountDownLatch? = null
    @Volatile var chatStatus = 200
    @Volatile var chatDetail = ""
    val asked = CopyOnWriteArrayList<Asked>()
    val gates = ConcurrentHashMap<String, CountDownLatch>()
    val rooms = ConcurrentHashMap<String, JsonObject>()
    val messages = CopyOnWriteArrayList<JsonObject>()
    val questions = CopyOnWriteArrayList<JsonObject>()
    val read = ConcurrentHashMap<String, Long>()
    private val streams = CopyOnWriteArrayList<OutputStream>()
    private val ids = AtomicLong(0)

    val listening: Int get() = streams.size

    private fun open(port: Int): HttpServer = HttpServer.create(InetSocketAddress("127.0.0.1", port), 0).apply {
        executor = pool
        createContext("/") { x -> runCatching { serve(x) }.onFailure { x.close() } }
        start()
    }

    fun down() {
        streams.clear()
        server.stop(0)
    }

    fun up() {
        server = open(port)
    }

    override fun close() = down()

    fun say(role: String, text: String, section: String = "diablo", clientId: String? = null): Long {
        val id = ids.incrementAndGet()
        messages += jsonOf("id" to id, "role" to role, "text" to text, "ts" to System.currentTimeMillis() / 1000.0, "section" to section, "meta" to jsonOf("client_id" to clientId))
        emit(jsonOf("kind" to "message", "section" to section, "id" to id, "role" to role))
        return id
    }

    fun emit(event: JsonObject) {
        for (out in streams) runCatching {
            synchronized(out) {
                out.write("data: $event\n\n".toByteArray())
                out.flush()
            }
        }.onFailure { streams -= out }
    }

    private fun serve(x: HttpExchange) {
        val path = x.requestURI.path
        val query = x.requestURI.query.orEmpty().split("&").filter { "=" in it }.associate { it.substringBefore("=") to it.substringAfter("=") }
        if (path == HubProof.PATH) {
            if (!knows) return answer(x, 403, jsonOf("detail" to "unknown"))
            return answer(x, 200, jsonOf("proof" to HubProof.mark(HubProof.key(token), "hub", query.getValue("nonce"))))
        }
        val body = parseJson(x.requestBody.readBytes().toString(Charsets.UTF_8)).obj ?: JsonObject(emptyMap())
        asked += Asked(x.requestMethod, path, body)
        if (path == "/v1/health") return answer(x, 200, jsonOf("role" to role, "ok" to true))
        if (path == "/v1/pair") {
            if (body.text("code") != code) return answer(x, 403, jsonOf("detail" to "unknown code"))
            return answer(x, 200, jsonOf("device" to jsonOf("id" to 7, "name" to body.text("name")), "token" to token, "hubs" to hubs))
        }
        if (x.requestHeaders.getFirst("X-Diablo-Token") != token) return answer(x, 401, jsonOf("detail" to "unknown device"))
        val room = rooms["${x.requestMethod} $path"]
        when {
            room != null -> {
                gates[path]?.await()
                answer(x, 200, room)
            }
            path == "/v1/events" -> {
                x.responseHeaders.add("Content-Type", "text/event-stream")
                x.sendResponseHeaders(200, 0)
                x.responseBody.write(": hello\n\n".toByteArray())
                x.responseBody.flush()
                streams += x.responseBody
            }
            path == "/v1/whoami" -> answer(x, 200, jsonOf("hubs" to hubs))
            path == "/v1/sections" -> answer(x, 200, jsonOf("sections" to listOf(jsonOf("id" to "diablo", "name" to "Diablo", "position" to 0), jsonOf("id" to "workout", "name" to "Workout", "position" to 1))))
            path == "/v1/read" && x.requestMethod == "POST" -> {
                val now = maxOf(read[body.text("section")] ?: 0, body.whole("id") ?: 0)
                read[body.text("section")] = now
                answer(x, 200, jsonOf("section" to body.text("section"), "id" to now))
            }
            path == "/v1/read" -> answer(x, 200, jsonOf("read" to read.toMap()))
            path.endsWith("/messages") -> {
                val section = path.split("/")[3]
                val after = query["after"]?.toLong() ?: 0
                answer(x, 200, jsonOf("messages" to messages.filter { it.text("section") == section && it.whole("id")!! > after && it.whole("id")!! < (query["before"]?.toLong() ?: Long.MAX_VALUE) }))
            }
            path == "/v1/chat" -> chat(x, body)
            path == "/v1/files" -> {
                slow?.await()
                answer(x, 200, jsonOf("id" to "f${ids.incrementAndGet()}", "name" to query["name"], "media_type" to "image/jpeg", "size" to 3))
            }
            path == "/v1/questions" -> answer(x, 200, jsonOf("questions" to questions.toList()))
            path.startsWith("/v1/questions/") -> {
                questions.removeIf { it.text("id") == path.split("/")[3] }
                val id = say("assistant", "Noted, sir.")
                answer(x, 200, jsonOf("reply" to "Noted, sir.", "id" to id, "user_id" to 0))
            }
            path == "/v1/tasks" -> answer(x, 200, jsonOf("tasks" to emptyList<Any>()))
            path == "/v1/busy" || path == "/v1/turns" -> answer(x, 200, jsonOf("turns" to emptyList<Any>()))
            else -> answer(x, 404, jsonOf("detail" to "Not Found"))
        }
    }

    private fun chat(x: HttpExchange, body: JsonObject) {
        if (chatStatus != 200) return answer(x, chatStatus, jsonOf("detail" to chatDetail))
        val client = body.text("client_id")
        val section = body.text("section")
        val had = messages.firstOrNull { it.text("role") == "user" && it.obj("meta")?.text("client_id") == client }
        val mine = had?.whole("id") ?: say("user", body.text("text"), section, client)
        hold?.await()
        val reply = "You said ${body.text("text")}, sir."
        val id = say("assistant", reply, section, client)
        answer(x, 200, jsonOf("reply" to reply, "id" to id, "user_id" to mine))
    }

    private fun answer(x: HttpExchange, status: Int, body: JsonObject) {
        val bytes = body.toString().toByteArray()
        x.responseHeaders.add("Content-Type", "application/json")
        x.sendResponseHeaders(status, bytes.size.toLong())
        x.responseBody.use { it.write(bytes) }
    }
}
