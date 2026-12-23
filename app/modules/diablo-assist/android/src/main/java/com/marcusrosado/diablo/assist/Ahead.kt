package com.marcusrosado.diablo.assist

/**
 * The head start: at a short pause, with words that leave nothing open, his line goes to the hub before he is surely
 * done, and nothing of the answer is shown or said until he is. Going on makes it void. The recording's thread asks
 * look() on every frame. It never makes his turn end sooner.
 */
class Ahead<T : Any>(private val begin: (String) -> T?, private val drop: (T) -> Unit) {
  private var tries = 0
  private var held: T? = null
  private var words = ""
  private var stretch = -1

  /**
   * reading is what the hub wrote down of everything up to this pause, or null. open: the sound or the phone's own
   * words say he is still thinking. run is how long he has been loud now, in ms.
   */
  fun look(at: Int, quiet: Int, reading: String?, open: Boolean, run: Int) {
    if (held != null && at != stretch && (run >= GOES_ON_MS || reading != null)) {
      if (reading != null && Thought.key(reading) == words) stretch = at else let()
    }
    if (held != null || tries >= TRIES || quiet < QUIET_MS || open || reading.isNullOrBlank() || Thought.open(reading)) return
    tries++
    words = Thought.key(reading)
    stretch = at
    held = begin(reading)
  }

  private fun let() {
    held?.let(drop)
    held = null
  }

  /** He is done and these are his words: the line that is on its way with them, or null, and then none is. */
  fun take(text: String): T? {
    if (held != null && Thought.key(text) != words) let()
    return held.also { held = null }
  }

  /** The line is not going anywhere: he stopped it, or nothing came of it. */
  fun stop() = let()

  companion object {
    const val QUIET_MS = 350
    const val TRIES = 2
    /** Loud for this long after the pause is him going on, not a click. */
    const val GOES_ON_MS = 100
  }
}
