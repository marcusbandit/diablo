package com.marcusrosado.diablo.wire

import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.ConnectException
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import okhttp3.Dns
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class HubProofTest {
  private val memory = File.createTempFile("hub-proof", null)
  private val servers = ArrayList<Server>()

  /** A server on a real socket: asked holds every request but the question, whole, and hello answers that one. null hangs up. */
  private inner class Server(@Volatile var perConnection: Int = Int.MAX_VALUE, private val takes: () -> String? = { answer(200, "ok") }, var hello: (key: String, nonce: String) -> String?) {
    val asked = CopyOnWriteArrayList<String>()
    val questions = AtomicInteger()
    val connections = AtomicInteger()
    private val door = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    val base = "http://127.0.0.1:${door.localPort}"

    init {
      servers += this
      thread(isDaemon = true) { runCatching { while (true) door.accept().let { thread(isDaemon = true) { runCatching { serve(it) }; it.close() } } } }
    }

    private fun serve(socket: Socket) {
      connections.incrementAndGet()
      val input = socket.getInputStream()
      repeat(perConnection) {
        val head = head(input) ?: return
        val size = Regex("(?i)content-length: (\\d+)").find(head)?.groupValues?.get(1)?.toInt() ?: 0
        val body = String(input.readNBytes(size))
        val said = if (head.startsWith("GET ${HubProof.PATH}?")) {
          questions.incrementAndGet()
          hello(KEY, head.substringAfter("nonce=").take(32)) ?: return
        } else {
          asked += head + body
          takes() ?: return
        }
        socket.getOutputStream().write(said.toByteArray())
      }
    }

    private fun head(input: InputStream): String? {
      val out = StringBuilder()
      while (!out.endsWith("\r\n\r\n")) out.append(input.read().also { if (it < 0) return null }.toChar())
      return out.toString()
    }

    fun close() = door.close()
  }

  private val hub = { key: String, nonce: String -> answer(200, "{\"proof\": \"${HubProof.mark(key, "hub", nonce)}\"}") }
  private val older = { _: String, _: String -> answer(404, "{\"detail\":\"Not Found\"}") }

  private fun client(): OkHttpClient = HubProof.client(HubProof(memory)).readTimeout(2, TimeUnit.SECONDS).build()

  private fun OkHttpClient.send(server: Server, token: String? = TOKEN, secret: String? = null, base: String = server.base) =
    newCall(
      Request.Builder().url(base + "/v1/chat").post(LINE.toRequestBody())
        .apply { token?.let { header(HubProof.TOKEN_HEADER, it) } }
        .apply { secret?.let { tag(HubProof.Secret::class.java, HubProof.Secret(it)) } }.build(),
    ).execute().use { it.body!!.string() }

  private fun refused(server: Server, client: OkHttpClient = client(), token: String? = TOKEN, secret: String? = null): String {
    val why = assertThrows(ConnectException::class.java) { client.send(server, token, secret) }
    assertTrue(why.message!!.contains("connect"))
    assertEquals(emptyList<String>(), server.asked.toList())
    return why.message!!
  }

  @After
  fun close() {
    servers.forEach { it.close() }
    memory.delete()
  }

  @Test
  fun bothEndsSignTheSameWay() {
    val nonce = "0123456789abcdef0123456789abcdef"
    assertEquals("5d44764c5275a74444eab03533cc4511d9170cfce0e38f5f23b57eea3b3afe71", HubProof.mark(KEY, "app", nonce))
    assertEquals("688f38d3f76a32fc9cfe5bca5cc9ac5abccede709d1e659ca1fe661688f300fb", HubProof.mark(KEY, "hub", nonce))
  }

  @Test
  fun theHubProvesItselfOncePerConnection() {
    val server = Server(hello = hub)
    val client = client()
    repeat(3) { assertEquals("ok", client.send(server)) }
    assertEquals(3, server.asked.size)
    assertEquals(1, server.questions.get())
    assertEquals(1, server.connections.get())
  }

  @Test
  fun nothingGoesToOneThatIsNotTheHub() {
    refused(Server { _, nonce -> answer(200, "{\"proof\": \"${HubProof.mark(HubProof.key("another"), "hub", nonce)}\"}") })
    refused(Server { key, nonce -> answer(200, "{\"proof\": \"${HubProof.mark(key, "app", nonce)}\"}") })
    assertTrue(refused(Server { _, _ -> answer(403, "{}") }).contains("does not know this device"))
    refused(Server { _, _ -> answer(200, "<html>Sign in</html>") })
    refused(Server { _, _ -> "HTTP/1.1 404 X\r\n\r\n" })
    refused(Server { _, _ -> null })
  }

  @Test
  fun anOlderHubIsTakenUntilOneHasProvedItself() {
    val old = Server(hello = older)
    assertEquals("ok", client().send(old))
    client().send(Server(hello = hub))
    old.asked.clear()
    refused(old)
    assertEquals("ok", client().send(old, token = "a new token"))
  }

  @Test
  fun aRequestWithItsOwnSecretNeverGoesToAnOlderHub() {
    refused(Server(hello = older), token = null, secret = TOKEN)
    assertEquals("ok", client().send(Server(hello = hub), token = null, secret = TOKEN))
  }

  @Test
  fun aRequestWithoutATokenAsksNothingAndTheNextOneOnItsConnectionDoes() {
    val server = Server(hello = hub)
    val client = client()
    client.send(server, token = null)
    assertEquals(0, server.questions.get())
    client.send(server)
    assertEquals(1, server.questions.get())
    assertEquals(1, server.connections.get())
  }

  @Test
  fun aConnectionTheHubClosedMeanwhileIsReplaced() {
    val server = Server(perConnection = 1, hello = hub)
    val client = client()
    client.send(server, token = null)
    server.perConnection = Int.MAX_VALUE
    val ask = Request.Builder().url(server.base + "/v1/tasks").header(HubProof.TOKEN_HEADER, TOKEN).build()
    assertEquals("ok", client.newCall(ask).execute().use { it.body!!.string() })
    assertEquals(2, server.connections.get())
    assertEquals(1, server.questions.get())
    assertEquals(2, server.asked.size)
  }

  @Test
  fun everyAddressOfANameIsTried() {
    val server = Server(hello = hub)
    val away = InetAddress.getByAddress("hub.example.com", byteArrayOf(127, 0, 0, 2))
    val here = InetAddress.getByAddress("hub.example.com", byteArrayOf(127, 0, 0, 1))
    val client = client().newBuilder().dns(object : Dns {
      override fun lookup(hostname: String) = listOf(away, here)
    }).build()
    assertEquals("ok", client.send(server, base = server.base.replace("127.0.0.1", "hub.example.com")))
    assertEquals(1, server.asked.size)
  }

  @Test
  fun aLineTheHubMayHaveGoesOutOnce() {
    val server = Server(hello = hub, takes = { null })
    assertThrows(IOException::class.java) { client().send(server) }
    assertEquals(1, server.asked.size)
  }

  private companion object {
    const val TOKEN = "token"
    const val LINE = "lights off"
    val KEY = HubProof.key(TOKEN)

    fun answer(code: Int, body: String) = "HTTP/1.1 $code X\r\nContent-Length: ${body.length}\r\n\r\n$body"
  }
}
