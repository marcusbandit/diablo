package com.marcusrosado.diablo.assist

import com.marcusrosado.diablo.wire.HubProof
import java.io.BufferedInputStream
import java.io.File
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import org.json.JSONObject

/**
 * A hub on a real socket that answers what a test tells it to and keeps connections open like the real one. A write that
 * throws Cut breaks the connection there, in the middle of the answer.
 */
class FakeHub(at: Int = 0, private val knows: Boolean = true, private val answer: (Asked) -> Answered) : AutoCloseable {
  class Cut : Exception()

  class Asked(val path: String, val headers: Map<String, String>, val body: ByteArray) {
    val json get() = JSONObject(body.toString(Charsets.UTF_8))
  }

  class Answered(val code: Int = 200, val write: (OutputStream) -> Unit) {
    constructor(body: String, code: Int = 200) : this(code, { it.write(body.toByteArray()) })
    constructor(body: ByteArray) : this(200, { it.write(body) })
  }

  private val server = ServerSocket(at, 50, InetAddress.getByName("127.0.0.1"))
  private val open = CopyOnWriteArrayList<Socket>()
  val asked = CopyOnWriteArrayList<Asked>()
  val connections = AtomicInteger()
  val port = server.localPort
  val base = "http://127.0.0.1:$port"

  init {
    thread(isDaemon = true) {
      try {
        while (true) server.accept().let { socket ->
          connections.incrementAndGet()
          open.add(socket)
          thread(isDaemon = true) { serve(socket) }
        }
      } catch (_: Exception) {
        server.close()
      }
    }
  }

  private fun serve(socket: Socket) = try {
    val input = BufferedInputStream(socket.getInputStream())
    val out = socket.getOutputStream()
    while (true) {
      val first = line(input) ?: break
      val headers = generateSequence { line(input)?.ifEmpty { null } }.associate { it.substringBefore(':').lowercase() to it.substringAfter(':').trim() }
      if (first.split(' ')[1].startsWith(HubProof.PATH)) {
        out.write(proof(first))
        out.flush()
        continue
      }
      val asked = Asked(first.split(' ')[1], headers, input.readNBytes(headers["content-length"]?.toInt() ?: 0))
      this.asked.add(asked)
      val said = answer(asked)
      out.write("HTTP/1.1 ${said.code} X\r\nTransfer-Encoding: chunked\r\n\r\n".toByteArray())
      said.write(object : OutputStream() {
        override fun write(b: Int) = write(byteArrayOf(b.toByte()), 0, 1)

        override fun write(b: ByteArray, off: Int, len: Int) {
          if (len == 0) return
          out.write("${len.toString(16)}\r\n".toByteArray())
          out.write(b, off, len)
          out.write("\r\n".toByteArray())
          out.flush()
        }
      })
      out.write("0\r\n\r\n".toByteArray())
      out.flush()
    }
  } catch (_: Exception) {
    socket.close()
  } finally {
    socket.close()
  }

  private fun proof(asked: String): ByteArray {
    val nonce = asked.substringAfter("nonce=").take(32)
    val key = listOf("token", "t").map(HubProof::key).firstOrNull { HubProof.mark(it, "app", nonce) in asked }
    val body = key?.takeIf { knows }?.let { "{\"proof\":\"${HubProof.mark(it, "hub", nonce)}\"}" } ?: "{}"
    return "HTTP/1.1 ${if (key == null || !knows) 403 else 200} X\r\nContent-Length: ${body.length}\r\n\r\n$body".toByteArray()
  }

  private fun line(input: BufferedInputStream): String? {
    val out = StringBuilder()
    while (true) {
      val b = input.read()
      if (b < 0) return null
      if (b == '\n'.code) return out.toString().trimEnd('\r')
      out.append(b.toChar())
    }
  }

  override fun close() {
    server.close()
    open.forEach { it.close() }
  }
}

/** The app's own client, with a memory that starts empty. */
fun client() = Wire.client(HubProof(File.createTempFile("hub-proof", null).apply { deleteOnExit() }))
