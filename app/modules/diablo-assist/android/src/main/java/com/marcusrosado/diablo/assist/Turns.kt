package com.marcusrosado.diablo.assist

/**
 * Whose turn it is. Each line of his is one, and so is sending him away. The next turn silences what the one before was
 * saying or was about to say, so no order of calls can leave a voice behind that starts later. Main thread only.
 */
class Turns(private val silence: () -> Unit) {
  @Volatile var now = 0
    private set

  fun next(): Int {
    silence()
    return ++now
  }
}
