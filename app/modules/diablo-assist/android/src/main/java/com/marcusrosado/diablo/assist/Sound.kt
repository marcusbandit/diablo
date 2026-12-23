package com.marcusrosado.diablo.assist

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.math.abs
import kotlin.math.sqrt

/**
 * One line of his voice as 16 bit samples, played while it still arrives. Whoever fetches it adds and finishes it,
 * whoever plays it reads what is there. felt is what the face shows through it, each from where in the line, 0 to 1.
 */
class Sound(val words: String = "", val rate: Int = RATE) {
  private var samples = ShortArray(rate * 2)
  private val watchers = CopyOnWriteArrayList<() -> Unit>()

  @Volatile var size = 0
    private set
  /** Nothing more comes. */
  @Volatile var over = false
    private set
  /** It broke off, or never came. */
  @Volatile var broken = false
    private set
  /** Something in it can be heard. */
  @Volatile var audible = false
    private set
  @Volatile var felt: List<Pair<Float, String>> = emptyList()

  /** The loudest STEP_MS so far, for a mouth that opens as wide in a quiet line as in a loud one. */
  @Volatile var top = 0.0
    private set
  private var step = 0.0
  private var stepped = 0

  fun add(more: ShortArray, count: Int = more.size) {
    if (count <= 0) return
    synchronized(this) {
      if (over) return
      if (size + count > samples.size) samples = samples.copyOf(maxOf(samples.size * 2, size + count))
      more.copyInto(samples, size, 0, count)
      val most = rate * STEP_MS / 1000
      for (at in 0 until count) {
        if (abs(more[at].toInt()) >= AUDIBLE) audible = true
        step += more[at].toDouble() * more[at]
        if (++stepped < most) continue
        top = maxOf(top, sqrt(step / most))
        step = 0.0
        stepped = 0
      }
      size += count
    }
    tell()
  }

  fun finish(whole: Boolean = true) {
    synchronized(this) {
      if (over) return
      broken = !whole
      over = true
    }
    tell()
  }

  /** The samples of a whole wav, brought to this sound's rate. False when it is none. */
  fun take(wav: ByteArray): Boolean {
    val (from, samples) = samples(wav) ?: return false
    add(if (from == rate) samples else Stretch(from).feed(samples))
    return samples.isNotEmpty()
  }

  /** Calls fn whenever more is there, and once now, on whichever thread brings it. */
  fun watch(fn: () -> Unit) {
    watchers.add(fn)
    fn()
  }

  fun unwatch(fn: () -> Unit) {
    watchers.remove(fn)
  }

  private fun tell() = watchers.forEach { it() }

  @Synchronized
  fun copy(from: Int, count: Int, into: ShortArray, at: Int) {
    samples.copyInto(into, at, from, from + count)
  }

  @Synchronized
  fun silent(from: Int, count: Int): Boolean {
    for (at in from until from + count) if (abs(samples[at].toInt()) >= AUDIBLE) return false
    return true
  }

  /** How loud it is around a sample, 0 to 1. */
  @Synchronized
  fun level(at: Int): Float {
    val from = at.coerceIn(0, size)
    val to = minOf(size, from + rate * STEP_MS / 1000)
    if (to <= from) return 0f
    var sum = 0.0
    for (i in from until to) sum += samples[i].toDouble() * samples[i]
    return (sqrt(sum / (to - from)) / maxOf(top, SOFT)).toFloat().coerceIn(0f, 1f)
  }

  /** How far into the line a sample is, 0 to 1: guessed from its words while the rest is still on its way. */
  fun share(at: Int): Float {
    val whole = if (over) size else maxOf(size, words.length * rate / CHARS_A_SECOND)
    return if (whole <= 0) 0f else (at.toFloat() / whole).coerceIn(0f, 1f)
  }

  companion object {
    const val RATE = 48_000
    private const val STEP_MS = 40
    private const val AUDIBLE = 330
    private const val SOFT = 600.0
    private const val CHARS_A_SECOND = 15

    /** A whole 16 bit wav, its channels mixed into one, or null when it is none. */
    fun of(wav: ByteArray, words: String = ""): Sound? {
      val (rate, samples) = samples(wav) ?: return null
      return Sound(words, rate).apply {
        add(samples)
        finish()
      }
    }

    private fun samples(wav: ByteArray): Pair<Int, ShortArray>? {
      if (wav.size < 12 || String(wav, 0, 4, Charsets.US_ASCII) != "RIFF") return null
      val bytes = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
      var at = 12
      var rate = 24_000
      var channels = 1
      while (at + 8 <= wav.size) {
        val kind = String(wav, at, 4, Charsets.US_ASCII)
        val body = at + 8
        val size = bytes.getInt(at + 4).let { if (it < 0 || it > wav.size - body) wav.size - body else it }
        if (kind == "fmt " && size >= 16) {
          channels = maxOf(1, bytes.getShort(body + 2).toInt())
          rate = bytes.getInt(body + 4)
          if (bytes.getShort(body + 14).toInt() != 16 || rate <= 0) return null
        } else if (kind == "data") {
          return rate to ShortArray(size / 2 / channels) { i ->
            var sum = 0
            for (channel in 0 until channels) sum += bytes.getShort(body + (i * channels + channel) * 2)
            (sum / channels).toShort()
          }
        }
        at = body + size + (size and 1)
      }
      return null
    }
  }
}

/** Samples at another rate brought to Sound.RATE as they come, on straight lines between them. */
class Stretch(from: Int) {
  private val step = from.toDouble() / Sound.RATE
  private var at = 0.0
  private var last: Short = 0
  private var begun = false

  fun feed(more: ShortArray): ShortArray {
    if (more.isEmpty()) return more
    if (step == 1.0) return more
    val all = if (begun) shortArrayOf(last) + more else more
    begun = true
    val out = ShortArray(((all.size - 1 - at) / step).toInt().coerceAtLeast(0) + 1)
    var count = 0
    while (at < all.size - 1 && count < out.size) {
      val i = at.toInt()
      out[count++] = (all[i] + (all[i + 1] - all[i]) * (at - i)).toInt().toShort()
      at += step
    }
    at -= all.size - 1
    last = all.last()
    return out.copyOf(count)
  }
}
