package com.marcusrosado.diablo.assist

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log

/**
 * His voice through the phone's current output, one reply at a time, its lines without a gap and the first of them while
 * it still arrives. Other sound is turned down only while he is heard and comes back the moment he stops. Main thread
 * only. routed: it goes where the speaker button on the voice page says (Route); off leaves it to the phone, as for
 * replies read aloud as media.
 */
class Speaker(usage: Int, private val routed: Boolean = true) {
  private val main = Handler(Looper.getMainLooper())
  private val speech = AudioAttributes.Builder()
    .setUsage(usage)
    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
    .build()

  @Volatile private var saying: Saying? = null

  val playing get() = saying != null

  /** How loud he is right now, 0 to 1. */
  val level: Float get() = saying?.run { reel.place(frame)?.let { it.sound.level(it.at) } } ?: 0f

  /** The line being said and how far into it he is, null between lines. */
  val place: Reel.Place? get() = saying?.run { reel.place(frame) }

  /** How much of the words given to him so far he has said, 0 to 1. */
  val share: Float get() = saying?.run { reel.share(frame) } ?: 0f

  /** What a reply being said tells whoever asked for it. All on the main thread. */
  interface Listener {
    /** The first sound is out. */
    fun started() {}

    /** So many of its lines have begun. */
    fun line(count: Int) {}

    /** Nothing sounds, though more may come; false when he goes on. */
    fun resting(yes: Boolean) {}

    /** Another app took the sound. */
    fun lost() {}

    /** It ended, true when all of it was heard. stop() ends it without this. */
    fun done(whole: Boolean) {}
  }

  /** Opens a reply to say. rate is what its sounds are recorded at. */
  fun begin(context: Context, listener: Listener, rate: Int = Sound.RATE): Saying {
    stop()
    return Saying(context.applicationContext, listener, rate).also {
      saying = it
      it.start()
    }
  }

  fun stop() {
    saying?.stop()
    saying = null
  }

  /** Ends one reply, when it is still the one being said. */
  fun stop(mine: Saying) {
    if (saying === mine) stop()
  }

  inner class Saying internal constructor(private val context: Context, private val listener: Listener, private val rate: Int) {
    internal val reel = Reel(rate)
    private val manager = context.getSystemService(AudioManager::class.java)

    @Volatile private var track: AudioTrack? = null
    @Volatile private var stopped = false
    @Volatile private var begun = false
    private var focus: AudioFocusRequest? = null
    private var unfollow: (() -> Unit)? = null

    internal val frame: Long
      get() = try {
        track?.playbackHeadPosition?.let { it.toLong() and 0xffffffffL } ?: 0L
      } catch (_: IllegalStateException) {
        0L
      }

    internal fun start() {
      if (routed) unfollow = Route.follow(context) { track?.let(::route) }
      Thread({ work() }, "speaker").start()
    }

    fun add(sound: Sound) = reel.add(sound)

    /** No line comes after those there are. */
    fun end() = reel.end()

    internal fun stop() {
      if (stopped) return
      stopped = true
      reel.end()
      synchronized(this) {
        try {
          track?.pause()
          track?.flush()
        } catch (_: IllegalStateException) {
          // It never sounded.
        }
      }
      quiet()
      unfollow?.invoke()
      unfollow = null
    }

    private fun tell(what: Listener.() -> Unit) = main.post { if (!stopped) listener.what() }

    private fun over(whole: Boolean) = main.post {
      if (stopped) return@post
      if (saying === this) saying = null
      stop()
      listener.done(whole)
    }

    private fun route(track: AudioTrack) {
      if (routed) track.preferredDevice = Route.device(context)
    }

    private fun quiet() = synchronized(this) {
      focus?.let { manager?.abandonAudioFocusRequest(it) }
      focus = null
    }

    /** Turns other sound down, false when the phone will not let him speak. */
    private fun ask(): Boolean = synchronized(this) {
      if (focus != null) return true
      if (stopped) return false
      val request = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
        .setAudioAttributes(speech)
        .setOnAudioFocusChangeListener({ change ->
          if (!stopped && (change == AudioManager.AUDIOFOCUS_LOSS || change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT)) {
            // Cut off before a sound came out, the reply still shows, silently.
            if (begun) listener.lost()
            over(false)
          }
        }, main)
        .build()
      if (manager?.requestAudioFocus(request) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) return false
      focus = request
      return true
    }

    private fun open(): AudioTrack? = synchronized(this) {
      if (stopped) return null
      val least = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)
      val made = AudioTrack.Builder()
        .setAudioAttributes(speech)
        .setAudioFormat(
          AudioFormat.Builder().setSampleRate(rate).setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build(),
        )
        .setTransferMode(AudioTrack.MODE_STREAM)
        .setBufferSizeInBytes(maxOf(least, rate * 2 * BUFFER_MS / 1000))
        .build()
      route(made)
      made.play()
      track = made
      made
    }

    private fun work() {
      var whole = false
      try {
        whole = say()
      } catch (e: Exception) {
        Log.w("DiabloSpeaker", "the sound stopped: ${e.message}")
      } finally {
        synchronized(this) {
          val mine = track
          track = null
          mine?.release()
        }
        reel.close()
        if (!stopped) over(whole)
      }
    }

    /**
     * Feeds the track until everything was heard. Silence goes after whatever is there when nothing more has come, since
     * a track that runs dry keeps what does not fill its buffer.
     */
    private fun say(): Boolean {
      val out = ShortArray(rate / 50)
      val still = ShortArray(out.size)
      var padded = 0
      var lines = 0
      var ended = false
      var quietSince = 0L
      var resting = false
      while (!stopped) {
        if (!ended) {
          val count = reel.next(out)
          if (count > 0) {
            if (!ask()) return false
            val to = track ?: open() ?: return false
            padded = 0
            if (to.write(out, 0, count) < 0) return false
            if (!begun) {
              begun = true
              tell { started() }
            }
            quietSince = 0
            if (resting) {
              resting = false
              tell { resting(false) }
            }
            val now = reel.started(frame)
            if (now > lines) {
              lines = now
              tell { line(now) }
            }
            continue
          }
          ended = count < 0
        }
        val to = track
        if (to == null) {
          if (ended) return false
          reel.await(IDLE_MS)
          continue
        }
        val at = frame
        val now = reel.started(at)
        if (now > lines) {
          lines = now
          tell { line(now) }
        }
        if (at >= reel.said) {
          if (ended) return true
          if (quietSince == 0L) quietSince = SystemClock.elapsedRealtime()
          val quiet = SystemClock.elapsedRealtime() - quietSince
          if (!resting && quiet > REST_MS) {
            resting = true
            tell { resting(true) }
          }
          if (quiet > GIVE_BACK_MS) quiet()
          reel.await(IDLE_MS)
          continue
        }
        if (padded < rate * PAD_MS / 1000) {
          val wrote = to.write(still, 0, still.size)
          if (wrote < 0) return false
          padded += wrote
          reel.skip(wrote)
        } else {
          Thread.sleep(POLL_MS)
          if (stuck(at)) return ended
        }
      }
      return false
    }

    private var last = -1L
    private var lastAt = 0L

    /** The phone's sound stands still though something is left: nothing will come of waiting. */
    private fun stuck(at: Long): Boolean {
      val now = SystemClock.elapsedRealtime()
      if (at != last) {
        last = at
        lastAt = now
      }
      return now - lastAt > STUCK_MS
    }
  }

  private companion object {
    const val BUFFER_MS = 120
    const val PAD_MS = 300
    const val POLL_MS = 5L
    const val IDLE_MS = 100L
    const val REST_MS = 250L
    const val GIVE_BACK_MS = 600L
    const val STUCK_MS = 1_500L
  }
}
