package com.marcusrosado.diablo.assist

import com.marcusrosado.diablo.wire.HubProof
import java.io.Closeable
import java.io.IOException
import java.net.SocketTimeoutException
import java.util.concurrent.TimeUnit
import okhttp3.Call
import okhttp3.ConnectionPool
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okio.BufferedSource

/**
 * The way to the hubs: they are asked in order and the first that takes a request answers it. Connections stay open
 * between calls, so the pieces of a line, the line itself and its sound do not each wait for a new one. Every call
 * blocks: never on the main thread.
 */
class Wire(private val bases: List<String>, private val token: String, private val client: OkHttpClient) {
  /** The hub that answered last, asked first from then on. */
  @Volatile var near: String? = null
    private set

  /** Lets go of a request at any moment, also before it was answered. */
  class Grip {
    private var call: Call? = null

    @Volatile var gone = false
      private set

    @Synchronized
    internal fun take(next: Call) {
      call = next
      if (gone) next.cancel()
    }

    @Synchronized
    fun cancel() {
      gone = true
      call?.cancel()
    }
  }

  /** An answer read while it still comes. */
  class Open(val base: String, private val response: Response) : Closeable {
    val source: BufferedSource get() = response.body!!.source()

    override fun close() = response.close()
  }

  private fun order(only: Int) = bases.take(only).let { asked -> asked.filter { it == near } + asked.filter { it != near } }

  /**
   * A POST, answered whole. data is made for the hub it goes to; answered gets the headers. at names the one hub to ask.
   * unseen: a request whose connection died under it may go out again by itself, without the caller knowing.
   */
  fun post(
    path: String,
    type: String,
    readMs: Int,
    extra: Map<String, String> = emptyMap(),
    retrySlow: Boolean = true,
    only: Int = Int.MAX_VALUE,
    at: String? = null,
    grip: Grip? = null,
    unseen: Boolean = true,
    answered: ((String) -> String?) -> Unit = {},
    data: (String) -> ByteArray,
  ): ByteArray = ask(path, type, readMs, extra, retrySlow, only, at, grip, unseen, data) { _, response ->
    response.use {
      val bytes = it.body?.bytes() ?: ByteArray(0)
      answered { name -> it.header(name) }
      bytes
    }
  }

  /** A POST whose answer is read as it comes. The caller closes it. */
  fun open(
    path: String,
    type: String,
    readMs: Int,
    retrySlow: Boolean = true,
    at: String? = null,
    grip: Grip? = null,
    data: (String) -> ByteArray,
  ): Open = ask(path, type, readMs, emptyMap(), retrySlow, Int.MAX_VALUE, at, grip, true, data) { base, response -> Open(base, response) }

  private fun <T> ask(
    path: String,
    type: String,
    readMs: Int,
    extra: Map<String, String>,
    retrySlow: Boolean,
    only: Int,
    at: String?,
    grip: Grip?,
    unseen: Boolean,
    data: (String) -> ByteArray,
    take: (String, Response) -> T,
  ): T {
    if (bases.isEmpty()) throw HubLink.Failure(UNPAIRED)
    val http = client.newBuilder().readTimeout(readMs.toLong(), TimeUnit.MILLISECONDS).retryOnConnectionFailure(unseen).build()
    var last: Exception? = null
    for (base in if (at != null) listOf(at) else order(only)) {
      val request = Request.Builder().url(base + path).header("X-Diablo-Token", token)
        .apply { extra.forEach { (name, value) -> header(name, value) } }
        .post(data(base).toRequestBody(type.toMediaTypeOrNull())).build()
      try {
        val response = http.newCall(request).also { grip?.take(it) }.execute()
        if (response.isSuccessful) return take(base, response).also { near = base }
        val refusal = refused(response.code, response.use { it.body?.string().orEmpty() })
        if (refusal !is HubLink.Wait || response.code == RUNNING) throw refusal
        if (last == null || refusal !is HubLink.Away) last = refusal
      } catch (e: SocketTimeoutException) {
        // A hub that took the request but answered too slowly may still be doing it: asking the next would do it twice.
        val connecting = e.message?.contains("connect", ignoreCase = true) == true
        if (!retrySlow && !connecting) throw HubLink.Failure("The hub took too long.")
        last = if (connecting) last ?: HubLink.Away(AWAY) else HubLink.Wait(AWAY)
      } catch (e: IOException) {
        if (grip?.gone == true) throw HubLink.Failure("Let go.")
        last = last ?: HubLink.Away(AWAY)
      }
      if (near == base) near = null
    }
    throw last ?: HubLink.Wait("No hub answered.")
  }

  /** A GET on the first hub that answers. */
  fun get(path: String, readMs: Int = 8_000, only: Int = Int.MAX_VALUE): ByteArray {
    val http = client.newBuilder().readTimeout(readMs.toLong(), TimeUnit.MILLISECONDS).build()
    var last: Exception? = null
    for (base in order(only)) {
      try {
        http.newCall(Request.Builder().url(base + path).header("X-Diablo-Token", token).build()).execute().use {
          if (!it.isSuccessful) throw HubLink.Failure("The hub answered ${it.code}.")
          return it.body?.bytes() ?: ByteArray(0)
        }
      } catch (e: IOException) {
        last = e
      }
    }
    throw HubLink.Failure(if (last != null) AWAY else "No hub answered.")
  }

  companion object {
    const val AWAY = "I cannot reach the hub right now."
    const val UNPAIRED = "Pair me in the app first, sir."
    private const val CONNECT_MS = 4_000L
    private const val RUNNING = 409
    private val WAIT_CODES = setOf(429, 502, 503, 504)

    /** The one client of every line: proof has each hub prove itself before anything goes to it. */
    fun client(proof: HubProof): OkHttpClient = OkHttpClient.Builder()
      .addNetworkInterceptor(proof)
      .connectTimeout(CONNECT_MS, TimeUnit.MILLISECONDS)
      .writeTimeout(20, TimeUnit.SECONDS)
      .connectionPool(ConnectionPool(6, 60, TimeUnit.SECONDS))
      .build()

    /**
     * What a hub's refusal means: a Wait when the same line may be sent again later. 409 is that hub still running the
     * line, so only it may answer it and no other is asked.
     */
    fun refused(code: Int, said: String): HubLink.Failure = when {
      code == 403 -> HubLink.Failure("The hub no longer knows this phone. Pair me again in the app.")
      code == 502 && said.contains("the agent failed") -> HubLink.Failure("That failed, sir.")
      code == RUNNING && said.contains("no such picture") -> HubLink.NoPicture()
      code == RUNNING || code == 502 && said.contains("the voice failed") -> HubLink.Wait(AWAY)
      code in WAIT_CODES -> HubLink.Away(AWAY)
      else -> HubLink.Unknown(code)
    }
  }
}
