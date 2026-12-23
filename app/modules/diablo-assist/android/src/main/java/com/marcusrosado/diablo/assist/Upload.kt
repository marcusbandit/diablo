package com.marcusrosado.diablo.assist

/**
 * A spoken line on its way to the hub while he says it (POST /v1/stt/line), so the end of it is all that is left to
 * send when he is done. add() takes what was recorded, piece() sends what the hub does not have yet, and read() has
 * it written down up to there. A piece that got lost is sent again with the next. After TRIES failures in a row the
 * line is broken, and the caller sends the whole clip the ordinary way.
 */
class Upload(private val send: (at: Int, data: ByteArray, read: String) -> Answer) {
  /** have: how much of the line the hub holds. missing: too little of it to read. read: the words, null when it did not write them down. */
  class Answer(val have: Int, val missing: Boolean = false, val read: Read? = null)

  class Broken : Exception("the line did not get through")

  private var data = ByteArray(START)
  private var size = 0
  private var sent = 0
  private var failures = 0
  private var going = false

  @get:Synchronized
  val broken get() = failures >= TRIES

  @get:Synchronized
  val waiting get() = size - sent

  @Synchronized
  fun add(bytes: ByteArray, count: Int = bytes.size) {
    if (size + count > data.size) data = data.copyOf(maxOf(data.size * 2, size + count))
    bytes.copyInto(data, size, 0, count)
    size += count
  }

  /** Whether piece() has something to do: enough waits, and no other piece is under way. */
  @Synchronized
  fun due(most: Int) = !going && !broken && size - sent >= most

  @Synchronized
  private fun next(): Pair<Int, ByteArray> {
    val at = sent
    sent = size
    return at to data.copyOfRange(at, size)
  }

  @Synchronized
  private fun landed(at: Int, count: Int, answer: Answer) {
    failures = 0
    if (answer.have < at + count) sent = minOf(sent, answer.have)
  }

  @Synchronized
  private fun lost(at: Int) {
    failures++
    sent = minOf(sent, at)
  }

  private fun go(read: String): Answer {
    val (at, piece) = next()
    val answer = try {
      send(at, piece, read)
    } catch (e: Exception) {
      lost(at)
      throw e
    }
    landed(at, piece.size, answer)
    return answer
  }

  /** Sends what waits. Blocks. */
  fun piece() {
    synchronized(this) {
      if (going || broken || size == sent) return
      going = true
    }
    try {
      go("")
    } catch (_: Exception) {
      // The next piece carries it.
    } finally {
      synchronized(this) { going = false }
    }
  }

  /** The words of the line up to now, null when the hub would not say. last: he is done, so any speech to text may read it. Blocks. */
  fun read(last: Boolean): Read? {
    val how = if (last) "last" else "early"
    repeat(TRIES) {
      if (broken) throw Broken()
      val answer = go(how)
      if (!answer.missing) return answer.read
    }
    throw Broken()
  }

  companion object {
    private const val START = 16_384
    private const val TRIES = 3
  }
}
