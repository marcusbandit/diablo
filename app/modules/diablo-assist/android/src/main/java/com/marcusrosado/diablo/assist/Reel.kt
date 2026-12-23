package com.marcusrosado.diablo.assist

/**
 * Lines of his voice as one run of samples: each starts at its first sound and ends right after its last, with a short
 * breath between two. The silence a voice puts around a line would hold his face speaking and the microphone shut.
 * One thread takes samples (next), any may add and look.
 */
class Reel(private val rate: Int = Sound.RATE) {
  private class Mark(val sound: Sound, val start: Long, val from: Int) {
    var end = Long.MAX_VALUE
  }

  /** Where the playing is: a line and the sample in it. */
  class Place(val sound: Sound, val at: Int)

  private class Span(val sound: Sound?, var from: Int, var left: Int)

  private val block = rate / 100
  private val sounds = ArrayList<Sound>()
  private val marks = ArrayList<Mark>()
  private val spans = ArrayDeque<Span>()
  private var current = 0
  private var at = 0
  private var held = 0
  private var begun = false
  private var ended = false
  private val more = { synchronized(this) { (this as Object).notifyAll() } }

  private var length = 0L
  private var skipped = 0
  private var paused = false

  /** The frame his voice ends at, as far as it was handed out. */
  @get:Synchronized
  var said = 0L
    private set

  @Synchronized
  fun add(sound: Sound) {
    sounds.add(sound)
    sound.watch(more)
  }

  /** No line comes after those there are. */
  @Synchronized
  fun end() {
    ended = true
    (this as Object).notifyAll()
  }

  @Synchronized
  fun close() = sounds.forEach { it.unwatch(more) }

  private fun span(sound: Sound?, from: Int, count: Int) {
    if (count > 0) spans.addLast(Span(sound, from, count))
  }

  /** Works out what comes next, true while there may be more of it at once. */
  private fun plan(): Boolean {
    val sound = sounds.getOrNull(current) ?: return false
    val there = sound.size - at
    if (there >= block || sound.over && there > 0) {
      val count = minOf(block, there)
      val silent = sound.silent(at, count)
      if (!begun && !silent) {
        val from = maxOf(0, at - LEAD_MS * rate / 1000)
        if (marks.isNotEmpty()) span(null, 0, BREATH_MS * rate / 1000 - skipped)
        mark(sound, from)
        begun = true
        held = at - from
      }
      if (begun) held += count
      at += count
      if (begun && !silent) {
        if (paused) mark(sound, at - held)
        span(sound, at - held, held)
        held = 0
      }
      return true
    }
    if (!sound.over || sound.size > at) return false
    if (begun) {
      if (!paused) {
        span(sound, at - held, minOf(held, TAIL_MS * rate / 1000))
        marks.last().end = length + spans.sumOf { it.left }
      }
    }
    current++
    at = 0
    held = 0
    begun = false
    paused = false
    return true
  }

  private fun mark(sound: Sound, from: Int) {
    marks.add(Mark(sound, length + spans.sumOf { it.left }, from))
    paused = false
    skipped = 0
  }

  /** Fills out with what comes next and says how much: 0 when nothing is there yet, -1 when everything was said. */
  @Synchronized
  fun next(out: ShortArray): Int {
    var filled = 0
    while (filled < out.size) {
      val span = spans.firstOrNull()
      if (span == null) {
        if (plan()) continue
        break
      }
      val count = minOf(span.left, out.size - filled)
      if (span.sound == null) out.fill(0, filled, filled + count) else span.sound.copy(span.from, count, out, filled)
      span.from += count
      span.left -= count
      filled += count
      length += count
      if (span.left == 0) spans.removeFirst()
    }
    if (filled > 0) said = length
    return if (filled > 0) filled else if (ended && current >= sounds.size) -1 else 0
  }

  /** So much silence was played after everything handed out so far, because nothing more was there. */
  @Synchronized
  fun skip(frames: Int) {
    if (begun && !paused) {
      marks.last().end = length
      paused = true
    }
    length += frames
    skipped += frames
  }

  /** Waits for more to come, for a while. */
  @Synchronized
  fun await(ms: Long) = (this as Object).wait(ms)

  private fun under(frame: Long) = marks.lastOrNull { it.start <= frame }

  /** What sounds at a frame of the run, null in a breath or after the end. */
  @Synchronized
  fun place(frame: Long): Place? = under(frame)?.takeIf { frame < it.end }?.let { Place(it.sound, it.from + (frame - it.start).toInt()) }

  /** How many lines have started by a frame. */
  @Synchronized
  fun started(frame: Long) = marks.filter { it.start <= frame }.distinctBy { it.sound }.size

  /** How much of all the words given to it was said by a frame, 0 to 1. */
  @Synchronized
  fun share(frame: Long): Float {
    val all = sounds.sumOf { it.words.length }
    if (all == 0) return under(frame)?.let { it.sound.share(it.from + (minOf(frame, it.end) - it.start).toInt()) } ?: 0f
    var words = 0f
    val heard = marks.filter { it.start <= frame }
    for (last in heard.filterIndexed { i, one -> heard.getOrNull(i + 1)?.sound !== one.sound }) {
      val done = frame >= last.end && (last !== heard.last() || last.sound.over)
      words += last.sound.words.length * if (done) 1f else last.sound.share(last.from + (minOf(frame, last.end) - last.start).toInt())
    }
    return (words / all).coerceIn(0f, 1f)
  }

  companion object {
    /** Kept in front of the first sound of a line, so a soft start is not clipped, and after its last. */
    const val LEAD_MS = 20
    const val TAIL_MS = 80
    const val BREATH_MS = 160
  }
}
