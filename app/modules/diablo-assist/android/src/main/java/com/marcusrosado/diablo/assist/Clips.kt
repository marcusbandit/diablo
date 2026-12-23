package com.marcusrosado.diablo.assist

import java.util.concurrent.ExecutionException
import java.util.concurrent.FutureTask

class Clips<T : Any>(private val most: Int = 20) {
  private val kept = object : LinkedHashMap<Pair<String?, String>, FutureTask<T>>(16, 0.75f, true) {
    override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Pair<String?, String>, FutureTask<T>>) = size > most
  }

  fun of(persona: String?, words: String, make: () -> T): T {
    val key = persona to words
    var mine: FutureTask<T>? = null
    val task = synchronized(kept) { kept[key] ?: FutureTask(make).also { kept[key] = it; mine = it } }
    mine?.run()
    return try {
      task.get()
    } catch (e: ExecutionException) {
      synchronized(kept) { kept.remove(key, task) }
      throw e.cause ?: e
    }
  }

  /** One that turned out bad is made again the next time. */
  fun forget(persona: String?, words: String, bad: T) = synchronized(kept) {
    val task = kept[persona to words]
    if (task != null && task.isDone && task.get() === bad) kept.remove(persona to words)
  }
}
