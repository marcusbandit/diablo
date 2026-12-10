package com.marcusrosado.diablo.watch

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.os.VibrationEffect
import android.os.Vibrator
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.coroutines.resume
import kotlin.math.sqrt
import kotlinx.coroutines.suspendCancellableCoroutine

/** His voice in, as a wav for the hub's speech to text, and Diablo's voice out of the watch speaker. */
class Voice(private val context: Context) {
    @Volatile private var stopping = AtomicBoolean(false)
    @Volatile private var stopper: (() -> Unit)? = null
    @Volatile private var player: MediaPlayer? = null
    @Volatile private var envelope: FloatArray? = null

    sealed interface Heard {
        data class Clip(val wav: ByteArray) : Heard
        data object Nothing : Heard
        data object NoMic : Heard
    }

    /** Ends the recording now; what was said so far is kept. */
    fun stop() = stopping.set(true)

    /**
     * Records until he has finished a line (Endpoint), stop is called, or nothing is said for a
     * while. Blocks: call it off the main thread. level gets each frame's loudness, 0 to 1.
     */
    @SuppressLint("MissingPermission")
    fun listen(level: (Float) -> Unit): Heard {
        val stopping = AtomicBoolean(false).also { stopping = it }
        val size = maxOf(AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), RATE / 5)
        val rec = try {
            AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, size)
        } catch (_: Exception) {
            return Heard.NoMic
        }
        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            rec.release()
            return Heard.NoMic
        }
        val pcm = ByteArrayOutputStream()
        val frame = ShortArray(RATE * Endpoint.FRAME_MS / 1000)
        val bytes = ByteBuffer.allocate(frame.size * 2).order(ByteOrder.LITTLE_ENDIAN)
        val end = Endpoint(maxMs = MAX_MS)
        try {
            rec.startRecording()
            buzz()
            while (true) {
                val n = rec.read(frame, 0, frame.size)
                if (n <= 0) break
                bytes.clear()
                var sum = 0.0
                for (i in 0 until n) {
                    sum += frame[i].toDouble() * frame[i]
                    bytes.putShort(frame[i])
                }
                pcm.write(bytes.array(), 0, n * 2)
                val rms = sqrt(sum / n)
                level((rms / 3000.0).coerceIn(0.0, 1.0).toFloat())
                if (stopping.get()) break
                when (end.frame(rms)) {
                    Endpoint.Step.DONE -> break
                    Endpoint.Step.UNHEARD -> return Heard.Nothing
                    Endpoint.Step.GO -> Unit
                }
            }
        } finally {
            runCatching { rec.stop() }
            rec.release()
        }
        if (!end.spoke && pcm.size() < RATE) return Heard.Nothing
        return Heard.Clip(wav(pcm.toByteArray()))
    }

    private fun wav(pcm: ByteArray): ByteArray {
        val head = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        head.put("RIFF".toByteArray()).putInt(36 + pcm.size).put("WAVE".toByteArray())
        head.put("fmt ".toByteArray()).putInt(16).putShort(1).putShort(1).putInt(RATE).putInt(RATE * 2).putShort(2).putShort(16)
        head.put("data".toByteArray()).putInt(pcm.size)
        return head.array() + pcm
    }

    /** Plays a wav and returns when it is done or was stopped. */
    suspend fun play(wav: ByteArray) {
        val file = File(context.cacheDir, "reply.wav")
        file.writeBytes(wav)
        envelope = envelopeOf(wav)
        suspendCancellableCoroutine { cont ->
            val p = MediaPlayer()
            var released = false
            fun done() {
                synchronized(p) {
                    if (released) return
                    released = true
                }
                if (player === p) player = null
                runCatching { p.release() }
                if (cont.isActive) cont.resume(Unit)
            }
            val stop = {
                runCatching { p.stop() }
                done()
            }
            stopper = stop
            try {
                p.setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build(),
                )
                p.setDataSource(file.path)
                p.setOnCompletionListener { done() }
                p.setOnErrorListener { _, _, _ -> done(); true }
                p.prepare()
                p.start()
                player = p
            } catch (_: Exception) {
                done()
            }
            cont.invokeOnCancellation { stop() }
        }
    }

    /** How loud his voice is at this moment of the reply, 0 to 1, for his mouth and the ring. */
    fun level(): Float {
        val p = player ?: return 0f
        val env = envelope ?: return 0f
        val at = try {
            p.currentPosition
        } catch (_: IllegalStateException) {
            return 0f
        }
        val i = at / ENV_MS
        return if (i in env.indices) env[i] else 0f
    }

    fun hush() {
        stopper?.invoke()
        stopper = null
    }

    fun buzz() {
        val vibrator = context.getSystemService(Vibrator::class.java) ?: return
        runCatching { vibrator.vibrate(VibrationEffect.createPredefined(VibrationEffect.EFFECT_TICK)) }
    }

    companion object {
        const val RATE = 16_000
        const val MAX_MS = 60_000
        const val ENV_MS = 40

        /** The loudness of a 16 bit wav in steps of ENV_MS, scaled so the loudest step is 1. */
        fun envelopeOf(wav: ByteArray): FloatArray? {
            if (wav.size < 12) return null
            val b = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
            var at = 12
            var rate = 24_000
            var channels = 1
            while (at + 8 <= wav.size) {
                val kind = String(wav, at, 4, Charsets.US_ASCII)
                val size = b.getInt(at + 4).let { if (it < 0 || it > wav.size - at - 8) wav.size - at - 8 else it }
                val body = at + 8
                if (kind == "fmt " && size >= 16) {
                    channels = maxOf(1, b.getShort(body + 2).toInt())
                    rate = b.getInt(body + 4)
                } else if (kind == "data") {
                    val end = body + size
                    val per = maxOf(1, rate * ENV_MS / 1000 * channels)
                    val steps = ArrayList<Float>()
                    var i = body
                    while (i + 2 <= end) {
                        var sum = 0.0
                        var n = 0
                        while (n < per && i + 2 <= end) {
                            val v = b.getShort(i).toDouble()
                            sum += v * v
                            i += 2
                            n++
                        }
                        steps.add(sqrt(sum / maxOf(n, 1)).toFloat())
                    }
                    val top = steps.maxOrNull() ?: return null
                    if (top <= 0f) return null
                    return FloatArray(steps.size) { (steps[it] / top).coerceIn(0f, 1f) }
                }
                at = body + size + (size and 1)
            }
            return null
        }
    }
}
