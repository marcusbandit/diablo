package com.marcusrosado.diablo.assist

import org.json.JSONObject
import java.util.concurrent.TimeUnit
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/**
 * The practice question he is answering: its id, and the language the hub expects the answer in. Only a
 * hub that reads a clip while he still talks names a language, so without one nothing here is used.
 */
data class Question(val id: String, val hear: String) {
  companion object {
    fun of(id: String?, hear: String?): Question? =
      if (id.isNullOrBlank() || hear.isNullOrBlank()) null else Question(id, hear)

    /** The open question of a reply's coach part, or null when it asks nothing. */
    fun from(coach: JSONObject?): Question? =
      if (coach?.optString("status") != "asking") null else of(coach.optString("id"), coach.optString("hear"))
  }
}

/**
 * What the hub wrote down of a clip. by names the speech to text that heard it. settled and quietMs are the
 * hub's word on an answer: whether the line already answers the question, and the quiet that ends his turn.
 */
data class Read(val text: String, val by: String, val settled: Boolean = false, val quietMs: Int = 0, val at: Long = 0)

/** What heard a line and when: by, the moment he fell silent, and how long after that the words were there. */
data class Timed(val by: String, val endedAt: Long, val wordsMs: Long) {
  fun json(now: Long): JSONObject = JSONObject().put("by", by).put("words_ms", wordsMs).put("sent_ms", maxOf(wordsMs, now - endedAt))
}

/**
 * Has the hub write down an answer in practice while it waits to hear whether he goes on, so the words are
 * there when his turn ends. What he said so far goes at every short pause, one clip at a time. A reading
 * holds only for the stretch of speech it heard to its end (Endpoint.stretch): a word after it makes it stale.
 * An ordinary line is read along the same way, and ends() is what its words say about his being done.
 * Nothing goes before reached(): a hub that does not answer would only hold his turn up.
 */
class EarlyRead(private val clock: () -> Long = System::currentTimeMillis) {
  private val lock = ReentrantLock()
  private val arrived = lock.newCondition()
  private var asked = -1
  private var askedWords = 0
  private var here = false
  private var busy = false
  private var off = false
  private var read: Read? = null
  private var of = -1

  /** The hub has answered: from now on it is asked to read along. */
  fun reached() = lock.withLock { here = true }

  /**
   * Whether what he said so far is to go to the hub now. The caller sends it and calls came() with what comes of it.
   * words is how many the live recognizer has: when it found more after a clip went, he may have gone on too softly
   * to start a new stretch, so once it has caught up the clip goes again. pause is the quiet it takes.
   */
  fun due(spoke: Boolean, quiet: Int, stretch: Int, words: Int = 0, pause: Int = PAUSE_MS): Boolean = lock.withLock {
    val more = stretch == asked && words > askedWords && quiet >= Endpoint.LATE_WORD_MS
    val now = here && !off && !busy && spoke && quiet >= pause && (stretch != asked || more)
    if (now) {
      asked = stretch
      askedWords = words
      busy = true
    }
    now
  }

  /** The reading of the clip that ended with this stretch. null: the hub has no speech to text of its own now, so it is not asked again. */
  fun came(stretch: Int, found: Read?) = lock.withLock {
    busy = false
    if (found == null) {
      off = true
      read = null
    } else {
      read = found.copy(at = clock())
      of = stretch
    }
    arrived.signalAll()
  }

  /** The reading that holds everything he said up to this stretch, or null. */
  fun holds(stretch: Int): Read? = lock.withLock { read?.takeIf { of == stretch && it.text.isNotBlank() } }

  /**
   * The quiet that ends his turn now, or null to leave it to the endpoint: what the hub said of his words,
   * longer when they stop on a filler, and up to WAIT_MS while a reading is on its way.
   */
  fun quiet(stretch: Int): Int? = lock.withLock {
    val found = holds(stretch)
    when {
      found == null -> if (here && !off && (busy || stretch != asked)) WAIT_MS else null
      found.settled -> 0
      Endpoint.endsOnFiller(found.text) -> maxOf(found.quietMs, TRAILING_MS)
      else -> found.quietMs
    }
  }

  /**
   * The quiet that ends an ordinary line now, or null to leave it to the endpoint: longer when its words leave something
   * open, shortMs for a short command. talked is how long he spoke. sound: his voice or the phone's own words say he
   * is still thinking. A reading on its way changes nothing, so he never waits for one.
   */
  fun ends(stretch: Int, sound: Boolean, talked: Int, shortMs: Int?): Int? {
    val text = holds(stretch)?.text ?: return null
    if (Thought.open(text)) return Endpoint.HOLD_MS
    if (sound || shortMs == null || talked > Thought.COMMAND_MS || !Thought.command(text)) return null
    return minOf(shortMs, Endpoint.QUIET_MS)
  }

  /** The reading of everything he said, waited for while it is still on its way. null when there is none. */
  fun last(stretch: Int, within: Long): Read? = lock.withLock {
    var left = TimeUnit.MILLISECONDS.toNanos(within)
    while (busy && asked == stretch && left > 0) left = arrived.awaitNanos(left)
    if (busy) null else holds(stretch)
  }

  companion object {
    /** A pause this long sends what he said so far. Shorter than any that ends a turn. */
    const val PAUSE_MS = 300
    /** After LONG_MS of talk each reading takes longer, so only a longer pause is worth one. */
    const val LONG_PAUSE_MS = 800
    const val LONG_MS = 20_000
    const val WAIT_MS = 3_500
    /** Quiet after words that stop on a filler, as at the desk (voice/practice.py, TRAILING_S). */
    const val TRAILING_MS = 2_600
  }
}
