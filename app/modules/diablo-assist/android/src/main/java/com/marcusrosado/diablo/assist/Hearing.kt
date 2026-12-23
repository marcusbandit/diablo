package com.marcusrosado.diablo.assist

import java.util.UUID

/**
 * One line being heard, and how much of it the hub already has: its sound goes up while he speaks (Upload), the hub
 * reads it along at his pauses (EarlyRead), and with words that are plainly whole it goes ahead (Ahead). Whatever of
 * that does not work out, the whole clip still goes the ordinary way. question is the practice question it answers;
 * plain is an ordinary line to him, not practice, dictation or a line with long pauses.
 */
internal class Hearing(
  private val go: (() -> Unit) -> Unit,
  private val wire: Wire,
  private val question: Question?,
  private val plain: Boolean,
) {
  /** A line that went ahead: the line as it was sent, the hub that has it and the answer as it comes, null when that has to be asked for again. */
  class Sent(val line: HubLink.Line, val base: String, val grip: Wire.Grip, val answer: Answer?, val at: Long)

  val early = EarlyRead()
  private val name = UUID.randomUUID().toString()
  private val before = ArrayList<ByteArray>()
  private var kind: String? = null
  private var opus: OpusIn? = null
  private val upload = Upload { at, data, read -> HubLink.piece(wire, name, kind ?: PCM, at, data, read, question) }

  private var closed = false
  @Volatile private var here = false
  @Volatile private var pushing = false
  @Volatile private var shortMs: Int? = null

  /** The hub takes a line ahead. */
  @Volatile var takesAhead = false
    private set

  /** Asks the hub what it takes, and has it get ready. Nothing waits for the answers. */
  fun open() {
    go {
      val made = if (question == null) OpusIn.open(upload::add) else null
      synchronized(this) {
        if (closed) {
          made?.finish(0)
          return@go
        }
        opus = made
        kind = if (made != null) OPUS else PCM
        before.forEach(::put)
        before.clear()
      }
      try {
        val opening = HubLink.warm(wire)
        if (plain) shortMs = opening.shortMs
        here = kind in opening.kinds
        if (here || question != null) early.reached()
      } catch (_: Exception) {
        // Nothing is read early then, and the whole clip goes to whichever hub answers.
      }
    }
    if (plain) go {
      try {
        takesAhead = HubLink.takesAhead(wire)
      } catch (_: Exception) {
        // It goes when he is done, as always.
      }
    }
  }

  private fun put(pcm: ByteArray) = opus?.frame(pcm) ?: upload.add(pcm)

  @Synchronized
  fun frame(pcm: ByteArray) {
    if (kind == null) before.add(pcm) else put(pcm)
  }

  /** Sends what waits while he speaks: a piece of about PIECE_MS, and what is left as he falls quiet. */
  fun push(spoke: Boolean, quiet: Int) {
    if (!here || !spoke || pushing || quiet > SETTLED_MS) return
    val most = if (quiet >= FALLS_QUIET_MS) 1 else if (kind == OPUS) OPUS_PIECE else PCM_PIECE
    if (!upload.due(most)) return
    pushing = true
    go {
      upload.piece()
      pushing = false
    }
  }

  /** What the hub hears in the line so far, on its own speech to text, or null when it has none now. clip is the line as a wav. Blocks. */
  fun readEarly(clip: () -> ByteArray): Read? = if (here) upload.read(last = false) else HubLink.readEarly(wire, clip(), question!!)

  /** The quiet that ends the line, or null to leave it to the endpoint. */
  fun ends(end: Endpoint, filler: Boolean): Int? = when {
    question != null -> early.quiet(end.stretch)
    plain -> early.ends(end.stretch, filler || end.drawnOut, end.voiced, shortMs)
    else -> null
  }

  /**
   * Whether the live recognizer has a word more than before that says he is still talking. count is how many it has, before
   * how many it had. In practice, once the hub has read it all, a recognizer that only catches up says nothing new, and a
   * word well after the last loud frame is him, speaking softly. An ordinary line stays open for every word.
   */
  fun news(end: Endpoint, count: Int, before: Int): Boolean =
    count > before && (question == null || early.holds(end.stretch) == null || end.sinceLoud >= Endpoint.LATE_WORD_MS)

  /** The line written down now that he is done, sending only what the hub does not have yet. Blocks. */
  fun read(clip: ByteArray): Read {
    if (here && opus?.finish(FINISH_MS) != false) {
      try {
        upload.read(last = true)?.let { return it }
      } catch (_: HubLink.Wait) {
        // The whole clip may still reach another hub.
      } catch (_: HubLink.Unknown) {
        // So does this one take it.
      } catch (_: Upload.Broken) {
        // The pieces never added up.
      }
    }
    return HubLink.transcribe(wire, clip, question)
  }

  @Synchronized
  fun close() {
    closed = true
    opus?.finish(0)
  }

  private companion object {
    const val OPUS = "opus"
    const val PCM = "pcm"
    const val OPUS_PIECE = 1_300
    const val PCM_PIECE = 12_800
    const val FALLS_QUIET_MS = 100
    const val SETTLED_MS = 300
    const val FINISH_MS = 400L
  }
}
