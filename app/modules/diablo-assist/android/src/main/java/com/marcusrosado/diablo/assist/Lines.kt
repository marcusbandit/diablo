package com.marcusrosado.diablo.assist

/**
 * The lines of one reply on their way to being said. The first is asked for at once, each next one when the line before
 * it starts to sound (one of only silence never does and is stepped over), so there is always one ready and little is made for nothing when he stops it. Lines that wait
 * together are asked for together, which reads better. open starts to fetch a line and returns its sound at once; ready
 * gets the sounds in order. One thread only; when a fetch ends the caller calls look().
 */
class Lines(private val open: (Piece) -> Sound, private val ready: (Sound) -> Unit) {
  /** message: the reply's id once it is stored. expressive: the same words with their cues, when they have any. */
  data class Piece(val text: String, val expressive: String = "", val message: Long? = null)

  private val waiting = ArrayDeque<Piece>()
  private val made = ArrayList<Sound>()
  private var started = 0
  private var ended = false
  private var told = false

  /** Nothing of it could be made: not one line has a sound. */
  val mute get() = made.isNotEmpty() && made.all { it.over && it.size == 0 }
  /** A line was lost, or broke off. */
  val torn get() = made.any { it.broken }
  /** Every line there will be has been asked for. */
  var asked: () -> Unit = {}

  fun add(piece: Piece) {
    if (ended || piece.text.isBlank()) return
    waiting.addLast(piece)
    look()
  }

  fun end() {
    ended = true
    look()
  }

  /** So many lines have begun to sound. */
  fun begun(count: Int) {
    started = maxOf(started, count)
    look()
  }

  fun look() {
    while (waiting.isNotEmpty()) {
      val last = made.lastOrNull()
      if (last != null && (!last.over || made.count { it.audible } > started)) return
      val sound = open(if (made.isEmpty()) waiting.removeFirst() else together())
      made.add(sound)
      ready(sound)
    }
    if (ended && !told) {
      told = true
      asked()
    }
  }

  private fun together(): Piece {
    var piece = waiting.removeFirst()
    while (waiting.isNotEmpty() && piece.text.length + waiting.first().text.length < TOGETHER && piece.message == waiting.first().message) {
      val next = waiting.removeFirst()
      val cued = piece.expressive.isNotEmpty() || next.expressive.isNotEmpty()
      piece = Piece(
        piece.text + " " + next.text,
        if (cued) piece.expressive.ifEmpty { piece.text } + " " + next.expressive.ifEmpty { next.text } else "",
        piece.message,
      )
    }
    return piece
  }

  companion object {
    private const val TOGETHER = 300
  }
}
