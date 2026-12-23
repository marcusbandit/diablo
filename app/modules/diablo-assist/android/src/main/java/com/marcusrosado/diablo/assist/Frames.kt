package com.marcusrosado.diablo.assist

import java.nio.ByteBuffer
import java.nio.ByteOrder
import org.json.JSONObject
import okio.BufferedSource

/** Samples out of what a voice was sent as. */
interface Decoder {
  fun feed(data: ByteArray): ShortArray

  /** The last of them. */
  fun end(): ShortArray

  fun close()
}

/** Bare samples at any rate. */
class Bare(rate: Int) : Decoder {
  private val stretch = Stretch(rate)

  override fun feed(data: ByteArray): ShortArray {
    val out = ShortArray(data.size / 2)
    ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(out)
    return stretch.feed(out)
  }

  override fun end() = ShortArray(0)

  override fun close() {}
}

/** The frames a spoken line comes as, each a letter, its length in two bytes and that many bytes (hub/speechframes.py). */
object Frames {
  /** Makes the decoder for a line's kind, tests bring their own. */
  var decoder: (codec: String, rate: Int, skip: Int) -> Decoder = { codec, rate, skip -> if (codec == "opus") OpusOut(rate, skip) else Bare(rate) }

  /** Reads a line into its sound. False when it broke off before its end. Blocks. */
  fun into(source: BufferedSource, sound: Sound): Boolean {
    var decoder: Decoder? = null
    try {
      while (!source.exhausted()) {
        val letter = source.readByte().toInt().toChar()
        val data = source.readByteArray(source.readShort().toLong() and 0xffff)
        when (letter) {
          'h' -> {
            val head = JSONObject(data.toString(Charsets.UTF_8))
            decoder?.close()
            decoder = this.decoder(head.optString("codec"), head.optInt("rate", Sound.RATE), head.optInt("skip"))
          }
          's' -> decoder?.feed(data)?.let { sound.add(it) }
          'f' -> sound.felt = HubLink.feelings(data.toString(Charsets.UTF_8))
          'e' -> {
            decoder?.end()?.let { sound.add(it) }
            return sound.size > 0
          }
        }
      }
      return false
    } finally {
      decoder?.close()
    }
  }
}
