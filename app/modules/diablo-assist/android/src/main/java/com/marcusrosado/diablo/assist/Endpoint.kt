package com.marcusrosado.diablo.assist

import kotlin.math.sqrt

/**
 * Decides, one 20 ms frame at a time, when Marcus has finished a line, the way a person hears a
 * turn end: about QUIET_MS of real quiet after speech. The gaps inside a sentence are shorter
 * than that, so they never end it. A line that stops on a filler ("um", "and") or on one drawn
 * out, steady sound gets HOLD_MS instead, because he is still thinking, not done. A tap or maxMs
 * ends it too.
 *
 * Speech is a frame well above the room's own level, which is learned as it goes, and it takes
 * ONSET_MS of it before a line counts as started, so a click or a bump of the phone never starts
 * the clock. New words from the live recognizer count as speech heard WORDS_LAG_MS ago at most,
 * since the recognizer runs behind the audio, and only for wordsAloneMs after the last loud frame,
 * so a television talking in the room ends the line.
 */
class Endpoint(
  private val quietMs: Int = QUIET_MS,
  private val holdMs: Int = HOLD_MS,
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
  /** Quiet since the last speech, as heard by this endpoint. */
  var quiet = 0
    private set
  private var voiced = 0
  private var sinceLoud = 0
  private var floor = -1.0

  // The loud stretch running now, a few short dips allowed, and how steady its level was.
  private var runMs = 0
  private var runGap = 0
  private var runN = 0
  private var runSum = 0.0
  private var runSq = 0.0
  private var drawnOut = false

  /**
   * One frame. [newWords] is true when the live recognizer's word count just grew, [anyWords]
   * when it has heard anything at all, and [trailingFiller] when its last word is a filler or a
   * word a sentence cannot end on.
   */
  fun frame(
    rms: Double,
    ms: Int = FRAME_MS,
    newWords: Boolean = false,
    anyWords: Boolean = false,
    trailingFiller: Boolean = false,
  ): Step {
    totalMs += ms
    val chiming = totalMs <= chimeMs
    if (!chiming) floor = when {
      floor < 0 -> rms
      rms < floor -> floor * 0.8 + rms * 0.2
      else -> floor + (rms - floor) * FLOOR_RISE
    }
    val loud = !chiming && rms > maxOf(SPEECH_MIN, floor * SPEECH_OVER_FLOOR)
    if (loud) voiced += ms
    if (voiced >= ONSET_MS || anyWords) spoke = true
    sinceLoud = if (loud) 0 else sinceLoud + ms
    track(loud, rms, ms)

    when {
      loud -> quiet = 0
      !chiming -> quiet += ms
    }
    if (newWords && sinceLoud < wordsAloneMs) quiet = minOf(quiet, WORDS_LAG_MS)

    val needed = if (trailingFiller || drawnOut) holdMs else quietMs
    return when {
      !spoke && totalMs > waitMs -> Step.UNHEARD
      spoke && quiet >= needed -> Step.DONE
      totalMs >= maxMs -> Step.DONE
      else -> Step.GO
    }
  }

  /** Follows the current loud stretch; once it ends, remembers whether it was one long, flat sound. */
  private fun track(loud: Boolean, rms: Double, ms: Int) {
    if (loud) {
      if (runMs == 0) drawnOut = false
      runMs += runGap + ms
      runGap = 0
      runN++
      runSum += rms
      runSq += rms * rms
      return
    }
    if (runMs == 0) return
    runGap += ms
    if (runGap <= RUN_GAP_MS) return
    val mean = runSum / runN
    val spread = sqrt(maxOf(0.0, runSq / runN - mean * mean)) / mean
    drawnOut = runMs >= DRAWN_MS && spread < DRAWN_SPREAD
    runMs = 0
    runGap = 0
    runN = 0
    runSum = 0.0
    runSq = 0.0
  }

  companion object {
    const val FRAME_MS = 20
    /** Quiet that ends a line: past the gaps inside a sentence, short of a wait. */
    const val QUIET_MS = 1_200
    /** Quiet that ends a line stopping on a filler or a drawn out sound. */
    const val HOLD_MS = 2_200
    const val WAIT_MS = 8_000
    const val MAX_MS = 8 * 60_000
    const val WORDS_ALONE_MS = 15_000
    /** How far the live recognizer's words run behind the sound they came from. */
    const val WORDS_LAG_MS = 600
    /** Loud frames, all told, before a line has started: more than a click, less than "yes". */
    const val ONSET_MS = 120
    const val SPEECH_MIN = 160.0
    const val SPEECH_OVER_FLOOR = 3.0
    const val FLOOR_RISE = 0.001
    /** Dips this short inside a loud stretch still belong to it. */
    const val RUN_GAP_MS = 60
    /** A loud stretch at least this long with a level this steady is an "ummm", not words. */
    const val DRAWN_MS = 500
    const val DRAWN_SPREAD = 0.25

    private val FILLERS = setOf(
      "um", "umm", "ummm", "uh", "uhh", "uhm", "er", "erm", "eh", "hmm", "hm", "mm", "ah",
      "and", "but", "so", "or", "because", "cause", "if", "then", "that", "which", "like",
      "the", "a", "an", "to", "of", "with", "for", "my", "your", "is", "was", "i",
      "øh", "øhm", "og", "men", "så", "eller", "fordi", "at",
    )

    /** Whether a line that stops on this text is likely to go on. */
    fun endsOnFiller(text: String): Boolean {
      val last = text.trim().substringAfterLast(' ').trim { !it.isLetter() }.lowercase()
      return last.isNotEmpty() && last in FILLERS
    }
  }
}
