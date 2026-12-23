package com.marcusrosado.diablo.assist

import java.util.Base64
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.json.JSONObject

/**
 * A screenshot on its way to the hub while he still talks (POST /v1/chat/picture), so his line only has to name it. A
 * line for another hub, or one said before the picture got there, carries it along.
 */
class Picture(private val data: ByteArray, private val type: String) {
  private class Kept(val base: String, val ref: String, val at: Long)

  @Volatile private var kept: Kept? = null
  @Volatile private var going: CountDownLatch? = null

  /** Sends it ahead to one hub, once. Blocks. */
  fun send(base: String, post: (ByteArray, String) -> String) {
    val mine = CountDownLatch(1)
    synchronized(this) {
      if (going != null || holds(base) != null) return
      going = mine
    }
    try {
      kept = Kept(base, post(data, type), System.nanoTime())
    } catch (_: Exception) {
      // It goes along with the line then.
    } finally {
      going = null
      mine.countDown()
    }
  }

  /** The hub may have lost it: a line carries it along from now on. */
  fun forget() {
    kept = null
  }

  private fun holds(base: String) = kept?.takeIf { it.base == base && System.nanoTime() - it.at < KEPT_NS }?.ref

  /** What a line says of it. One that is nearly there is waited for: sending it again would take longer. */
  fun json(base: String): JSONObject {
    going?.await(WAIT_MS, TimeUnit.MILLISECONDS)
    holds(base)?.let { return JSONObject().put("ref", it) }
    return JSONObject().put("data", Base64.getEncoder().encodeToString(data)).put("media_type", type)
  }

  companion object {
    /** The hub keeps one for ten minutes (hub/shots.py). */
    private const val KEPT_NS = 8 * 60_000_000_000L
    private const val WAIT_MS = 1_500L
  }
}
