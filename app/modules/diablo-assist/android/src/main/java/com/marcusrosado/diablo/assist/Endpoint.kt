package com.marcusrosado.diablo.assist

/**
 * Decides, one 20 ms frame at a time, when Marcus has finished a line. He talks slowly, with
 * pauses and fillers, so only a long stretch of real quiet ends it, or a tap, or maxMs.
 * Speech is a frame well above the room's own level, which is learned as it goes; new words from
 * the live recognizer count as speech too, so a quiet voice is never taken for silence, but only
 * for wordsAloneMs after the last loud frame, so a television talking in the room ends the line.
 */
class Endpoint(
  private val quietMs: Int = QUIET_MS,
  private val waitMs: Int = WAIT_MS,
  private val maxMs: Int = MAX_MS,
  private val chimeMs: Int = 0,
  private val wordsAloneMs: Int = WORDS_ALONE_MS,
) {
  enum class Step { GO, DONE, UNHEARD }

  var spoke = false
    private set
  var totalMs = 0
    private set
  private var quiet = 0
  private var sinceLoud = 0
  private var floor = -1.0

  fun frame(rms: Double, ms: Int = FRAME_MS, newWords: Boolean = false, anyWords: Boolean = false): Step {
    totalMs += ms
    val chiming = totalMs <= chimeMs
    if (!chiming) floor = when {
      floor < 0 -> rms
      rms < floor -> floor * 0.8 + rms * 0.2
      else -> floor + (rms - floor) * FLOOR_RISE
    }
    val loud = !chiming && rms > maxOf(SPEECH_MIN, floor * SPEECH_OVER_FLOOR)
    if (loud || anyWords) spoke = true
    sinceLoud = if (loud) 0 else sinceLoud + ms
    if (loud || (newWords && sinceLoud < wordsAloneMs)) quiet = 0 else if (!chiming) quiet += ms
    return when {
      !spoke && totalMs > waitMs -> Step.UNHEARD
      spoke && quiet > quietMs -> Step.DONE
      totalMs >= maxMs -> Step.DONE
      else -> Step.GO
    }
  }

  companion object {
    const val FRAME_MS = 20
    const val QUIET_MS = 4_500
    const val WAIT_MS = 8_000
    const val MAX_MS = 8 * 60_000
    const val WORDS_ALONE_MS = 15_000
    const val SPEECH_MIN = 160.0
    const val SPEECH_OVER_FLOOR = 3.0
    const val FLOOR_RISE = 0.001
  }
}
