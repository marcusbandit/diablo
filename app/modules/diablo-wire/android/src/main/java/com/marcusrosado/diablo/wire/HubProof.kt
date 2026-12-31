package com.marcusrosado.diablo.wire

import java.io.EOFException
import java.io.File
import java.io.IOException
import java.net.ConnectException
import java.net.Proxy
import java.net.Socket
import java.net.SocketException
import java.net.SocketTimeoutException
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.WeakHashMap
import java.util.concurrent.TimeUnit
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import okhttp3.Connection
import okhttp3.ConnectionPool
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.Response
import okio.BufferedSink

/**
 * Over plain http a request with this device's token goes out only on a connection whose other end knows that token
 * (docs/api.md, "The hub proves itself"). The question goes first on that same connection, once, and a hub that does not
 * answer it right is one that could not be reached. Over https the certificate says who it is. Use as a network interceptor.
 *
 * memory keeps the token a hub has proved, and from then on a hub that does not know the question is not taken any more.
 */
class HubProof(private val memory: File) : Interceptor {
  /** What the hub has to know when a request carries no token: put on it as a tag. Such a request never goes to a hub that does not know the question. */
  class Secret(val value: String)

  private class Once(private val body: RequestBody) : RequestBody() {
    override fun contentType() = body.contentType()
    override fun contentLength() = body.contentLength()
    override fun writeTo(sink: BufferedSink) = body.writeTo(sink)
    override fun isOneShot() = true
  }

  private val open = WeakHashMap<Socket, String>()

  override fun intercept(chain: Interceptor.Chain): Response {
    val request = chain.request()
    val connection = chain.connection()
    if (request.isHttps || connection == null) return chain.proceed(request)
    val named = request.tag(Secret::class.java)?.value
    val secret = named ?: request.header(TOKEN_HEADER)
    val socket = connection.socket()
    val before = synchronized(open) { open.put(socket, open[socket] ?: "") }
    if (secret == null) return chain.proceed(request)
    val key = key(secret)
    if (before == key) return chain.proceed(request)
    try {
      ask(socket, connection, request, key, strict = named != null || proved(key))
    } catch (e: IOException) {
      runCatching { socket.close() }
      // A connection the hub had closed by now: on a closed socket nothing leaves, and OkHttp opens a new one.
      if (before != null && (e is EOFException || e is SocketException)) return chain.proceed(request)
      throw ConnectException("Failed to connect to the hub: ${e.message}").apply { initCause(e) }
    }
    synchronized(open) { open[socket] = key }
    return chain.proceed(request)
  }

  /** Keeps that a hub proved this token, for one that came over a proved connection. */
  fun keep(secret: String) = remember(key(secret))

  private fun proved(key: String): Boolean = try {
    memory.readText() == print(key)
  } catch (_: IOException) {
    false
  }

  private fun remember(key: String) {
    if (proved(key)) return
    try {
      memory.parentFile?.mkdirs()
      memory.writeText(print(key))
    } catch (_: IOException) {
      // The next connection keeps it.
    }
  }

  private fun ask(socket: Socket, connection: Connection, request: Request, key: String, strict: Boolean) {
    val nonce = ByteArray(16).also { SecureRandom().nextBytes(it) }.hex()
    val url = request.url.newBuilder().encodedPath(PATH).encodedQuery("nonce=$nonce&mark=${mark(key, "app", nonce)}").fragment(null).build()
    val target = if (connection.route().proxy.type() == Proxy.Type.HTTP) url.toString() else "$PATH?${url.encodedQuery}"
    val host = if (':' in url.host) "[${url.host}]" else url.host
    val patience = socket.soTimeout
    val until = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(WAIT_MS)
    try {
      socket.getOutputStream().run {
        write("GET $target HTTP/1.1\r\nHost: $host:${url.port}\r\nAccept: application/json\r\n\r\n".toByteArray())
        flush()
      }
      val head = StringBuilder()
      while (!head.endsWith("\r\n\r\n")) {
        if (head.length >= HEAD_MAX) throw IOException("its answer is too long")
        head.append(next(socket, until).toChar())
      }
      val lines = head.lines()
      val code = lines.first().split(' ').getOrNull(1)?.toIntOrNull()
      val size = lines.firstOrNull { it.startsWith("content-length:", ignoreCase = true) }?.substringAfter(':')?.trim()?.toIntOrNull()
      if (size == null || size !in 0..BODY_MAX) throw IOException("its answer has no size")
      val body = ByteArray(size) { next(socket, until).toByte() }.toString(Charsets.UTF_8)
      if (code == 404 && !strict) return
      if (code == 403) throw IOException("it does not know this device")
      val proof = PROOF.find(body)?.groupValues?.get(1).orEmpty()
      if (code != 200 || !MessageDigest.isEqual(proof.toByteArray(), mark(key, "hub", nonce).toByteArray())) throw IOException("it is not the hub")
      remember(key)
    } finally {
      runCatching { socket.soTimeout = patience }
    }
  }

  /** One byte at a time, so that nothing of what comes after is taken from OkHttp. */
  private fun next(socket: Socket, until: Long): Int {
    val left = TimeUnit.NANOSECONDS.toMillis(until - System.nanoTime())
    if (left <= 0) throw SocketTimeoutException("it said nothing")
    socket.soTimeout = left.toInt()
    return socket.getInputStream().read().also { if (it < 0) throw EOFException("it hung up") }
  }

  companion object {
    /**
     * A client for one of the app's own parts. Every address of a hub's name is tried until one takes the connection, and
     * a request with a body goes out once: when its connection breaks, whether the hub has it is for the caller to ask.
     */
    fun client(proof: HubProof): OkHttpClient.Builder = OkHttpClient.Builder()
      .addInterceptor { chain ->
        val request = chain.request()
        chain.proceed(request.body?.let { request.newBuilder().method(request.method, Once(it)).build() } ?: request)
      }
      .addNetworkInterceptor(proof)
      .connectionPool(ConnectionPool(4, 4, TimeUnit.SECONDS))

    const val TOKEN_HEADER = "X-Diablo-Token"
    const val PATH = "/v1/proof"
    private const val WAIT_MS = 8_000L
    private const val HEAD_MAX = 8_192
    private const val BODY_MAX = 8_192
    private val PROOF = Regex("\"proof\"\\s*:\\s*\"([0-9a-f]{64})\"")

    private fun ByteArray.hex() = joinToString("") { "%02x".format(it) }

    private fun sha(text: String) = MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).hex()

    /** The hub keeps a token only as this hash, so this is what both ends sign with. */
    fun key(secret: String) = sha(secret)

    private fun print(key: String) = sha(key)

    fun mark(key: String, side: String, nonce: String): String =
      Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(key.toByteArray(), "HmacSHA256")) }.doFinal("$side $nonce".toByteArray()).hex()
  }
}
