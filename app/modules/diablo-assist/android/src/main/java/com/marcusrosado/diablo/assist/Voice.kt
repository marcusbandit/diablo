package com.marcusrosado.diablo.assist

import android.content.Context
import android.os.Handler
import android.os.Looper

/**
 * One reply on its way through the speaker: its lines are fetched while the one before is said (Lines) and played
 * without a gap (Speaker). make starts to fetch a line and returns its sound at once. Main thread only. at once: it
 * is said as soon as its first sound is here; otherwise that waits for play().
 */
class Voice(
  private val speaker: Speaker,
  private val context: Context,
  private val events: Events,
  private val atOnce: Boolean = true,
  private val make: (Lines.Piece, Wire.Grip) -> Sound,
) {
  interface Events : Speaker.Listener {
    /** The first sound is here. */
    fun ready() {}

    /** Nothing of it can be heard: no voice could make its first line. */
    fun mute() {}
  }

  private val main = Handler(Looper.getMainLooper())
  private val sounds = ArrayList<Sound>()
  private val grips = ArrayList<Wire.Grip>()
  private var saying: Speaker.Saying? = null
  private var heard = false
  private var over = false
  private var given = 0
  private var stopped = false
  private val lines = Lines(::open, ::queue)

  init {
    lines.asked = {
      over = true
      saying?.end()
    }
  }

  val torn get() = lines.torn

  /** How much of all its words was said, 0 to 1. */
  val share get() = if (given == 0) speaker.share else speaker.share * sounds.sumOf { it.words.length } / given

  fun add(piece: Lines.Piece) {
    if (stopped) return
    given += piece.text.length
    lines.add(piece)
  }

  /** No line comes after those there are. */
  fun end() {
    if (!stopped) lines.end()
  }

  private fun open(piece: Lines.Piece): Sound {
    val grip = Wire.Grip().also { grips.add(it) }
    return make(piece, grip)
  }

  private fun queue(sound: Sound) {
    sounds.add(sound)
    saying?.add(sound)
    var here = false
    var done = false
    sound.watch {
      if (!here && sound.size > 0) {
        here = true
        main.post { came() }
      }
      if (!done && sound.over) {
        done = true
        main.post { fetched() }
      }
    }
  }

  private fun came() {
    if (stopped || heard) return
    heard = true
    events.ready()
    if (atOnce) play()
  }

  private fun fetched() {
    if (stopped) return
    if (lines.mute) {
      stop()
      events.mute()
    } else {
      lines.look()
    }
  }

  /** Says it, from its start. */
  fun play() {
    if (stopped) return
    val listener = object : Speaker.Listener by events {
      override fun line(count: Int) {
        lines.begun(count)
        events.line(count)
      }
    }
    saying = speaker.begin(context, listener, sounds.firstOrNull()?.rate ?: Sound.RATE).also { saying ->
      sounds.forEach(saying::add)
      if (over) saying.end()
    }
  }

  /** Ends it at once and fetches nothing more. */
  fun stop() {
    if (stopped) return
    stopped = true
    grips.forEach { it.cancel() }
    saying?.let(speaker::stop)
  }
}
