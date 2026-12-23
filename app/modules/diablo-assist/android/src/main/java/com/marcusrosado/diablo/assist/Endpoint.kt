package com.marcusrosado.diablo.assist

import kotlin.math.sqrt

/**
 * Decides, one 20 ms frame at a time, when Marcus has finished a line, the way a person hears a
 * turn end: about QUIET_MS of real quiet after speech. The gaps inside a sentence are shorter
 * than that, so they never end it. A line that stops on a filler ("um", "and") or on one drawn
 * out, steady sound gets HOLD_MS instead, because he is still thinking, not done. A tap or maxMs
 * ends it too.
 *
 * Speech is a frame well above the room's own level, which is learned as it goes. A line starts
 * only after ONSET_MS of it close together, so a click or a bump of the phone, or a few of them
 * apart, never starts the clock.
 *
 * New words from the live recognizer count as speech too, but the recognizer runs behind the
 * audio. A word that comes within LATE_WORD_MS of a loud frame belongs to that speech, so it
 * counts as heard WORDS_LAG_MS ago at most and a late word adds little. A word with no loud frame
 * before it for longer is a voice too quiet for the level to catch, so the quiet starts over. Words
 * count only for wordsAloneMs after the last loud frame, so a television talking in the room ends
 * the line.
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
  /** Counts the stretches of speech: one more each time he speaks again after quiet. */
  var stretch = 0
    private set
  /** Loud time since he started, in ms. */
  var voiced = 0
    private set
  /** Time since the last loud frame, whatever the recognizer heard after it. */
  var sinceLoud = 0
    private set
  private var floor = -1.0

  // The loud stretch running now, a few short dips allowed, and the levels of its last DRAWN_MS.
  private var runMs = 0
  private var runGap = 0
  private val tail = ArrayDeque<Double>()
  /** Whether the last loud stretch ended on one long, flat sound. */
  var drawnOut = false
    private set
  /** How long he has been loud without a break now, in ms, 0 while he is quiet. */
  val run get() = runMs

  /**
   * One frame. [newWords] is true when the live recognizer's word count just grew, [anyWords]
   * when it has heard anything at all, and [trailingFiller] when its last word is a filler or a
   * word a sentence cannot end on. [needed] is the quiet that ends the line when whoever read his
   * words knows better than the sound alone.
   */
  fun frame(
    rms: Double,
    ms: Int = FRAME_MS,
    newWords: Boolean = false,
    anyWords: Boolean = false,
    trailingFiller: Boolean = false,
    needed: Int? = null,
  ): Step {
    totalMs += ms
    val chiming = totalMs <= chimeMs
    if (!chiming) floor = when {
      floor < 0 -> rms
      rms < floor -> floor * 0.8 + rms * 0.2
      else -> floor + (rms - floor) * FLOOR_RISE
    }
    val loud = !chiming && rms > maxOf(SPEECH_MIN, floor * SPEECH_OVER_FLOOR)
    sinceLoud = if (loud) 0 else sinceLoud + ms
    if (loud) voiced += ms else if (!spoke && sinceLoud > ONSET_GAP_MS) voiced = 0
    if (voiced >= ONSET_MS || anyWords) spoke = true
    track(loud, rms, ms)

    val before = quiet
    when {
      loud -> quiet = 0
      !chiming -> quiet += ms
    }
    if (newWords && sinceLoud < wordsAloneMs) {
      quiet = if (sinceLoud < LATE_WORD_MS) minOf(quiet, WORDS_LAG_MS) else 0
    }

    if (before > 0 && quiet == 0) stretch++

    val enough = needed ?: if (trailingFiller || drawnOut) holdMs else quietMs
    return when {
      !spoke && totalMs > waitMs -> Step.UNHEARD
      spoke && quiet >= enough -> Step.DONE
      totalMs >= maxMs -> Step.DONE
      else -> Step.GO
    }
  }

  /** Follows the current loud stretch; once it ends, remembers whether it ended on one long, flat sound. */
  private fun track(loud: Boolean, rms: Double, ms: Int) {
    if (loud) {
      if (runMs == 0) drawnOut = false
      runMs += runGap + ms
      runGap = 0
      tail.addLast(rms)
      while (tail.size * ms > DRAWN_MS) tail.removeFirst()
      return
    }
    if (runMs == 0) return
    runGap += ms
    if (runGap <= RUN_GAP_MS) return
    drawnOut = tail.size * ms >= DRAWN_MS && spread(tail) < DRAWN_SPREAD
    runMs = 0
    runGap = 0
    tail.clear()
  }

  private fun spread(levels: Collection<Double>): Double {
    val mean = levels.average()
    val sq = levels.sumOf { it * it } / levels.size
    return sqrt(maxOf(0.0, sq - mean * mean)) / mean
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
    /** A word this soon after a loud frame is the recognizer catching up, not new speech. */
    const val LATE_WORD_MS = 1_000
    /** Loud frames before a line has started: more than a click, less than "yes". */
    const val ONSET_MS = 120
    /** Loud frames further apart than this are separate bumps and never add up to a start. */
    const val ONSET_GAP_MS = 300
    const val SPEECH_MIN = 160.0
    const val SPEECH_OVER_FLOOR = 3.0
    const val FLOOR_RISE = 0.001
    /** Dips this short inside a loud stretch still belong to it. */
    const val RUN_GAP_MS = 60
    /** A loud stretch whose last DRAWN_MS has a level this steady ends on an "ummm", not a word. */
    const val DRAWN_MS = 500
    const val DRAWN_SPREAD = 0.25

    // Fillers, and words a finished sentence does not end on. Words that often close one ("so",
    // "like", "for", "that") are left out, so a finished line never waits longer for them.
    private val FILLERS = setOf(
      "um", "umm", "ummm", "uh", "uhh", "uhm", "er", "erm", "eh", "hmm", "hm", "mm", "ah",
      "and", "but", "or", "because", "cause", "the", "a", "an", "to",
      "øh", "øhm", "og", "men", "eller", "fordi",
    )
    private val JAPANESE_FILLERS = listOf("えっと", "えーと", "ええと", "あの", "あのー", "うーん")

    private val JAPANESE = Regex("[\\u3040-\\u30ff\\u3400-\\u4dbf\\u4e00-\\u9fff]")

    /** How many words the live recognizer has. Japanese has no spaces, so there each letter counts. */
    fun words(text: String): Int =
      if (text.isBlank()) 0 else text.trim().split(Regex("\\s+")).size + JAPANESE.findAll(text).count()

    /** Whether a line that stops on this text is likely to go on. */
    fun endsOnFiller(text: String): Boolean {
      val last = text.trim().substringAfterLast(' ').trim { !it.isLetter() }.lowercase()
      return last.isNotEmpty() && (last in FILLERS || JAPANESE_FILLERS.any { last.endsWith(it) })
    }
  }
}
