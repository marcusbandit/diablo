package com.marcusrosado.diablo.assist

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.io.Closeable
import java.io.File
import java.nio.FloatBuffer
import kotlin.random.Random

/**
 * His names heard on the phone, the way the desk's ears hear them (voice/wake.py): openWakeWord
 * turns each 80 ms of 16 kHz audio into one 96 number embedding, and each trained name's model
 * reads the last 16 of those. A name wakes when its score stays over its threshold for its
 * patience in a row. This is openWakeWord's streaming code, step for step, so the models score
 * here what they score on the desk.
 */
class WakeEar(dir: File, words: List<WakePack.Word>) : Closeable {
  private class Name(val name: String, val model: OrtSession, val threshold: Float, val patience: Int) {
    var runs = 0
    var score = 0f
  }

  private val env = OrtEnvironment.getEnvironment()
  private val options = OrtSession.SessionOptions().apply {
    setIntraOpNumThreads(1)
    setInterOpNumThreads(1)
  }
  private val mel = env.createSession(File(dir, WakePack.MEL).path, options)
  private val embedding = env.createSession(File(dir, WakePack.EMBEDDING).path, options)
  private val names = words.map { Name(it.name, env.createSession(File(dir, it.file).path, options), it.threshold, it.patience) }
  private val melIn = mel.inputNames.first()
  private val embeddingIn = embedding.inputNames.first()

  private val raw = ShortArray(CHUNK + CONTEXT)
  private val mels = ArrayDeque<FloatArray>()
  private val features = ArrayDeque<FloatArray>()
  private var predictions = 0

  /** How close the nearest name came on the last chunk, as a share of its threshold. */
  @Volatile var level = 0f
    private set

  init {
    reset()
  }

  /** Back to a fresh start, as after openWakeWord's reset: no name can wake for the next few chunks. */
  fun reset() {
    raw.fill(0)
    mels.clear()
    repeat(WINDOW) { mels.addLast(FloatArray(MELS) { 1f }) }
    features.clear()
    val noise = ShortArray(RATE * 4) { Random.nextInt(-1000, 1000).toShort() }
    val spec = melspectrogram(noise)
    var i = 0
    while (i + WINDOW <= spec.size) {
      features.addLast(embed(spec.subList(i, i + WINDOW)))
      i += 8
    }
    while (features.size > FRAMES) features.removeFirst()
    predictions = 0
    names.forEach { it.runs = 0 }
    level = 0f
  }

  /** Feeds exactly CHUNK samples. Returns the name that woke, or null. */
  fun feed(chunk: ShortArray): String? {
    require(chunk.size == CHUNK)
    System.arraycopy(raw, CHUNK, raw, 0, CONTEXT)
    System.arraycopy(chunk, 0, raw, CONTEXT, CHUNK)
    for (row in melspectrogram(raw)) mels.addLast(row)
    while (mels.size > WINDOW) mels.removeFirst()
    features.addLast(embed(mels.toList()))
    while (features.size > FRAMES) features.removeFirst()

    val input = FloatArray(FRAMES * EMBEDDING)
    features.forEachIndexed { i, f -> System.arraycopy(f, 0, input, i * EMBEDDING, EMBEDDING) }
    val warm = predictions >= WARMUP
    predictions++
    var fired: Name? = null
    var nearest = 0f
    OnnxTensor.createTensor(env, FloatBuffer.wrap(input), longArrayOf(1, FRAMES.toLong(), EMBEDDING.toLong())).use { x ->
      for (n in names) {
        n.score = if (warm) n.model.run(mapOf(n.model.inputNames.first() to x)).use { out -> first(out) } else 0f
        nearest = maxOf(nearest, n.score / n.threshold)
        n.runs = if (n.score >= n.threshold) n.runs + 1 else 0
        val best = fired
        if (n.runs >= n.patience && (best == null || n.score / n.threshold > best.score / best.threshold)) fired = n
      }
    }
    level = nearest
    if (fired != null) names.forEach { it.runs = 0 }
    return fired?.name
  }

  private fun first(out: OrtSession.Result): Float {
    val tensor = out[0] as OnnxTensor
    return tensor.floatBuffer.get(0)
  }

  /** The mel rows of a stretch of audio, scaled the way openWakeWord scales them. */
  private fun melspectrogram(audio: ShortArray): List<FloatArray> {
    val data = FloatArray(audio.size) { audio[it].toFloat() }
    OnnxTensor.createTensor(env, FloatBuffer.wrap(data), longArrayOf(1, audio.size.toLong())).use { x ->
      mel.run(mapOf(melIn to x)).use { out ->
        val buffer = (out[0] as OnnxTensor).floatBuffer
        val rows = buffer.remaining() / MELS
        return List(rows) { r -> FloatArray(MELS) { c -> buffer.get(r * MELS + c) / 10f + 2f } }
      }
    }
  }

  private fun embed(window: List<FloatArray>): FloatArray {
    val data = FloatArray(WINDOW * MELS)
    window.forEachIndexed { i, row -> System.arraycopy(row, 0, data, i * MELS, MELS) }
    OnnxTensor.createTensor(env, FloatBuffer.wrap(data), longArrayOf(1, WINDOW.toLong(), MELS.toLong(), 1)).use { x ->
      embedding.run(mapOf(embeddingIn to x)).use { out ->
        val buffer = (out[0] as OnnxTensor).floatBuffer
        return FloatArray(EMBEDDING) { buffer.get(it) }
      }
    }
  }

  override fun close() {
    names.forEach { it.model.close() }
    embedding.close()
    mel.close()
    options.close()
  }

  companion object {
    const val RATE = 16000
    const val CHUNK = 1280
    private const val CONTEXT = 480
    private const val WINDOW = 76
    private const val MELS = 32
    private const val EMBEDDING = 96
    private const val FRAMES = 16
    private const val WARMUP = 5
  }
}
