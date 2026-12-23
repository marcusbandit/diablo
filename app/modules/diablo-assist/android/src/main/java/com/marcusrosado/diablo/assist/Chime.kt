package com.marcusrosado.diablo.assist

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.min
import kotlin.math.sin

/**
 * The sounds of a turn, the same bell tones the desk's ears make (voice/chime.py): listen rises
 * a fifth when he starts hearing, done falls back down it when he stops, never is one low note
 * when nothing was heard or something failed.
 */
object Chime {
  enum class Sound(val notes: List<Pair<Double, Double>>) {
    LISTEN(listOf(880.0 to 0.0, 1318.5 to 0.085)),
    DONE(listOf(1318.5 to 0.0, 880.0 to 0.085)),
    NEVER(listOf(659.3 to 0.0)),
  }

  private const val RATE = 48000
  private const val SECONDS = 0.55
  private const val DECAY = 7.0
  private const val LEVEL = 0.22

  /** How long the listening chime sounds before it has faded enough to record over. */
  const val LISTEN_MS = 300L

  private val play = Executors.newSingleThreadScheduledExecutor()
  private var last: AudioTrack? = null
  private val rendered = ConcurrentHashMap<Sound, ShortArray>()
  private val attributes = AudioAttributes.Builder()
    .setUsage(AudioAttributes.USAGE_ASSISTANT)
    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
    .build()

  private fun render(sound: Sound): ShortArray {
    val length = ((sound.notes.maxOf { it.second } + SECONDS + 0.05) * RATE).toInt()
    val out = DoubleArray(length)
    for ((freq, start) in sound.notes) {
      val begin = (start * RATE).toInt()
      val n = (SECONDS * RATE).toInt()
      for (i in 0 until min(n, length - begin)) {
        val t = i.toDouble() / RATE
        val tone = sin(2 * PI * freq * t) * exp(-t * DECAY) +
          0.32 * sin(2 * PI * freq * 2.0 * t) * exp(-t * 12.0) +
          0.12 * sin(2 * PI * freq * 3.01 * t) * exp(-t * 18.0)
        out[begin + i] += tone * min(t / 0.006, 1.0)
      }
    }
    val peak = out.maxOf { abs(it) } + 1e-9
    return ShortArray(length) { (out[it] / peak * LEVEL * 32767).toInt().toShort() }
  }

  /** Works the sounds out ahead, so the first of them does not wait for it. */
  fun ready() = play.execute { Sound.entries.forEach(::pcm) }

  private fun pcm(sound: Sound) = rendered.getOrPut(sound) { render(sound) }

  private fun let(track: AudioTrack?) {
    if (track == null || track !== last) return
    last = null
    track.release()
  }

  /** Plays a sound at once and without waiting for it. One still fading gives way to the next. */
  fun play(sound: Sound) {
    play.execute {
      val pcm = pcm(sound)
      let(last)
      try {
        val track = AudioTrack.Builder()
          .setAudioAttributes(attributes)
          .setAudioFormat(
            AudioFormat.Builder().setSampleRate(RATE).setEncoding(AudioFormat.ENCODING_PCM_16BIT)
              .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build(),
          )
          .setTransferMode(AudioTrack.MODE_STATIC)
          .setBufferSizeInBytes(pcm.size * 2)
          .build()
        last = track
        // Where he speaks, so a chime never comes from the earpiece while his voice comes from the speaker.
        track.preferredDevice = Route.device(null)
        track.write(pcm, 0, pcm.size)
        track.play()
        play.schedule({ let(track) }, pcm.size * 1000L / RATE + 100, TimeUnit.MILLISECONDS)
      } catch (_: Exception) {
        // A sound that could not play is only a missing cue.
        let(last)
      }
    }
  }
}
