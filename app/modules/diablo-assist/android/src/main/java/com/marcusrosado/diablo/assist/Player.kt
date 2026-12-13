package com.marcusrosado.diablo.assist

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.os.Handler
import android.os.Looper
import java.io.File

/**
 * Plays one clip of his voice at a time through the phone's current output, with other sound turned
 * down meanwhile and back up after. Main thread only.
 */
class Player(usage: Int) {
  private val main = Handler(Looper.getMainLooper())
  private val speech = AudioAttributes.Builder()
    .setUsage(usage)
    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
    .build()
  private var player: MediaPlayer? = null
  private var audio: AudioManager? = null
  private var focus: AudioFocusRequest? = null

  val playing get() = player != null

  /** Where the clip is now, in ms, or null when none plays. */
  val position: Int?
    get() = try {
      player?.currentPosition
    } catch (_: IllegalStateException) {
      null
    }

  /** How much of the clip has played, 0 to 1. */
  val share: Float
    get() = try {
      player?.let { if (it.duration > 0) it.currentPosition.toFloat() / it.duration else 0f } ?: 0f
    } catch (_: IllegalStateException) {
      0f
    }

  /**
   * started: the first sound is out. lost: another app took the sound after that. done: it ended,
   * true when it played to the end. stop() ends it with no done.
   */
  fun play(context: Context, file: File, started: () -> Unit, lost: () -> Unit, done: (Boolean) -> Unit) {
    stop()
    val manager = context.getSystemService(AudioManager::class.java)
    val p = MediaPlayer()
    var begun = false
    var ended = false
    val finish = { ok: Boolean ->
      if (!ended) {
        ended = true
        if (player === p) stop()
        done(ok)
      }
    }
    val request = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
      .setAudioAttributes(speech)
      .setOnAudioFocusChangeListener({ change ->
        if (change == AudioManager.AUDIOFOCUS_LOSS || change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) {
          // Cut off before a sound came out, the reply still shows, silently.
          if (begun) lost()
          finish(false)
        }
      }, main)
      .build()
    if (manager == null || manager.requestAudioFocus(request) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
      p.release()
      done(false)
      return
    }
    audio = manager
    focus = request
    player = p
    try {
      p.setAudioAttributes(speech)
      p.setDataSource(file.path)
      p.setOnPreparedListener {
        if (player === p) {
          it.start()
          begun = true
          started()
        }
      }
      p.setOnCompletionListener { finish(true) }
      p.setOnErrorListener { _, _, _ ->
        finish(false)
        true
      }
      p.prepareAsync()
    } catch (e: Exception) {
      finish(false)
    }
  }

  fun stop() {
    player?.let {
      player = null
      try {
        it.stop()
      } catch (_: IllegalStateException) {
        // Never started: nothing to stop.
      }
      it.release()
    }
    focus?.let { audio?.abandonAudioFocusRequest(it) }
    focus = null
  }
}
