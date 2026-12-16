package com.marcusrosado.diablo.assist

import java.util.concurrent.ExecutionException
import java.util.concurrent.FutureTask

class Clips(private val most: Int = 20) {
  private val kept = object : LinkedHashMap<Pair<String?, String>, FutureTask<ByteArray>>(16, 0.75f, true) {
    override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Pair<String?, String>, FutureTask<ByteArray>>) = size > most
  }

  fun of(persona: String?, words: String, make: () -> ByteArray): ByteArray {
    val key = persona to words
    var mine: FutureTask<ByteArray>? = null
    val task = synchronized(kept) { kept[key] ?: FutureTask(make).also { kept[key] = it; mine = it } }
    mine?.run()
    return try {
      task.get()
    } catch (e: ExecutionException) {
      synchronized(kept) { kept.remove(key, task) }
      throw e.cause ?: e
    }
  }
}
