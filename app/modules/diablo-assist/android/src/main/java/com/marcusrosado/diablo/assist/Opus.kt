package com.marcusrosado.diablo.assist

import android.media.MediaCodec
import android.media.MediaFormat
import android.os.Build
import android.util.Log
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/** Opus packets of 20 ms to samples, one channel. */
class OpusOut(private val rate: Int, skip: Int) : Decoder {
  private val codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_AUDIO_OPUS)
  private val info = MediaCodec.BufferInfo()
  private var fed = 0L

  init {
    val head = ByteBuffer.allocate(19).order(ByteOrder.LITTLE_ENDIAN)
      .put("OpusHead".toByteArray()).put(1).put(1).putShort(skip.toShort()).putInt(rate).putShort(0).put(0)
    head.flip()
    try {
      codec.configure(
        MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_OPUS, rate, 1).apply {
          setByteBuffer("csd-0", head)
          setByteBuffer("csd-1", nanos(skip * 1_000_000_000L / rate))
          setByteBuffer("csd-2", nanos(SEEK_NS))
        },
        null, null, 0,
      )
      codec.start()
    } catch (e: Exception) {
      codec.release()
      throw e
    }
  }

  private fun nanos(value: Long): ByteBuffer = ByteBuffer.allocate(8).order(ByteOrder.nativeOrder()).putLong(value).apply { flip() }

  private fun put(data: ByteArray, flags: Int): ShortArray {
    var out = ShortArray(0)
    while (true) {
      val at = codec.dequeueInputBuffer(WAIT_US)
      if (at >= 0) {
        codec.getInputBuffer(at)!!.apply {
          clear()
          put(data)
        }
        codec.queueInputBuffer(at, 0, data.size, fed, flags)
        fed += PACKET_US
        break
      }
      out += drain(0)
    }
    return out + drain(0)
  }

  private fun drain(waitUs: Long): ShortArray {
    var out = ShortArray(0)
    while (true) {
      val at = codec.dequeueOutputBuffer(info, waitUs)
      if (at == MediaCodec.INFO_TRY_AGAIN_LATER) return out
      if (at < 0) continue
      val more = ShortArray(info.size / 2)
      codec.getOutputBuffer(at)!!.apply {
        position(info.offset)
        limit(info.offset + info.size)
        order(ByteOrder.nativeOrder()).asShortBuffer().get(more)
      }
      codec.releaseOutputBuffer(at, false)
      out += more
      if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return out
    }
  }

  override fun feed(data: ByteArray) = put(data, 0)

  override fun end() = put(ByteArray(0), MediaCodec.BUFFER_FLAG_END_OF_STREAM) + drain(END_US)

  override fun close() = try {
    codec.stop()
  } catch (_: IllegalStateException) {
    // Already broken off.
  } finally {
    codec.release()
  }

  private companion object {
    const val WAIT_US = 5_000L
    const val END_US = 50_000L
    const val PACKET_US = 20_000L
    const val SEEK_NS = 80_000_000L
  }
}

/**
 * What the microphone hears, made into Opus packets on a thread of its own, each behind its length in two bytes, the
 * way POST /v1/stt/line takes them. frame() never waits; finish() does, until the last packet is out.
 */
class OpusIn(private val codec: MediaCodec, private val out: (ByteArray) -> Unit) {
  private val frames = LinkedBlockingQueue<ByteArray>()
  private val done = CountDownLatch(1)

  @Volatile private var failed = false

  init {
    Thread({ work() }, "opus-in").apply { isDaemon = true }.start()
  }

  fun frame(pcm: ByteArray) {
    if (!failed) frames.offer(pcm)
  }

  /** True when all of it is out. */
  fun finish(within: Long): Boolean {
    frames.offer(ByteArray(0))
    return done.await(within, TimeUnit.MILLISECONDS) && !failed
  }

  private fun work() {
    val info = MediaCodec.BufferInfo()
    var fed = 0L
    try {
      while (true) {
        val pcm = frames.take()
        val last = pcm.isEmpty()
        while (true) {
          val at = codec.dequeueInputBuffer(WAIT_US)
          if (at >= 0) {
            codec.getInputBuffer(at)!!.apply {
              clear()
              put(pcm)
            }
            codec.queueInputBuffer(at, 0, pcm.size, fed * 1_000_000L / 2 / RATE, if (last) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0)
            fed += pcm.size
            break
          }
          drain(info, 0)
        }
        if (drain(info, if (last) END_US else 0) || last) return
      }
    } catch (e: Exception) {
      failed = true
      Log.w("DiabloTalk", "the line could not be made smaller: ${e.message}")
    } finally {
      try {
        codec.stop()
      } catch (_: IllegalStateException) {
        // It never came that far.
      }
      codec.release()
      done.countDown()
    }
  }

  /** True once the last packet is out. */
  private fun drain(info: MediaCodec.BufferInfo, waitUs: Long): Boolean {
    while (true) {
      val at = codec.dequeueOutputBuffer(info, waitUs)
      if (at == MediaCodec.INFO_TRY_AGAIN_LATER) return false
      if (at < 0) continue
      if (info.size > 0 && info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0) {
        val packet = ByteArray(info.size + 2)
        packet[0] = (info.size shr 8).toByte()
        packet[1] = info.size.toByte()
        codec.getOutputBuffer(at)!!.apply {
          position(info.offset)
          get(packet, 2, info.size)
        }
        out(packet)
      }
      codec.releaseOutputBuffer(at, false)
      if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return true
    }
  }

  companion object {
    private const val RATE = 16_000
    private const val BITRATE = 24_000
    private const val WAIT_US = 5_000L
    private const val END_US = 50_000L

    /** An encoder for the microphone's sound, or null on a phone that has none (before Android 10). */
    fun open(out: (ByteArray) -> Unit): OpusIn? {
      if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return null
      var codec: MediaCodec? = null
      return try {
        codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_OPUS)
        codec.configure(
          MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_OPUS, RATE, 1).apply {
            setInteger(MediaFormat.KEY_BIT_RATE, BITRATE)
            setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, RATE / 5)
          },
          null, null, MediaCodec.CONFIGURE_FLAG_ENCODE,
        )
        codec.start()
        OpusIn(codec, out)
      } catch (_: Exception) {
        codec?.release()
        null
      }
    }
  }
}
