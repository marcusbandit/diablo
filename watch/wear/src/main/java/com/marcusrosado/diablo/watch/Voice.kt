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
        suspendCancellableCoroutine { cont ->
            val p = MediaPlayer()
            var released = false
            fun done() {
                synchronized(p) {
                    if (released) return
                    released = true
                }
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
            } catch (_: Exception) {
                done()
            }
            cont.invokeOnCancellation { stop() }
        }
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
    }
}
