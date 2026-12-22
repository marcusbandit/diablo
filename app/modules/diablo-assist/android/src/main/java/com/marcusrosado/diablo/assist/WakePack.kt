package com.marcusrosado.diablo.assist

import android.content.Context
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/**
 * The wake word models, fetched from the hub (GET /v1/wake, hub/parts/phone/wakepack.py) and kept in the
 * app's own files, so the phone listens for exactly the names the desk was trained on. A copy
 * that was fetched once keeps working while the hub is away.
 */
object WakePack {
  const val MEL = "melspectrogram.onnx"
  const val EMBEDDING = "embedding_model.onnx"
  private const val KEPT = "wake.json"

  data class Word(val name: String, val file: String, val threshold: Float, val patience: Int)

  fun dir(context: Context) = File(context.filesDir, "wake").apply { mkdirs() }

  /** The names this phone can hear now, from the last manifest that was fetched in full. */
  fun words(context: Context): List<Word> {
    val kept = File(dir(context), KEPT)
    if (!kept.isFile) return emptyList()
    return try {
      parse(JSONObject(kept.readText())).filter { File(dir(context), it.file).isFile }
    } catch (_: Exception) {
      emptyList()
    }
  }

  fun ready(context: Context) =
    words(context).isNotEmpty() && File(dir(context), MEL).isFile && File(dir(context), EMBEDDING).isFile

  private fun parse(manifest: JSONObject): List<Word> {
    val words = manifest.optJSONObject("words") ?: return emptyList()
    return words.keys().asSequence().mapNotNull { name ->
      val w = words.optJSONObject(name) ?: return@mapNotNull null
      val file = w.optString("file")
      val threshold = w.optDouble("threshold", Double.NaN)
      if (file.isEmpty() || file.contains('/') || threshold.isNaN()) null
      else Word(name, file, threshold.toFloat(), maxOf(1, w.optInt("patience", 2)))
    }.sortedBy { if (it.name == "diablo") 0 else 1 }.toList()
  }

  /**
   * Asks the hub for the models and downloads what changed. Returns true when the set on disk
   * changed. Throws when the hub cannot be reached or has none yet. Blocks.
   */
  fun refresh(context: Context): Boolean {
    val manifest = JSONObject(HubLink.getBytes(context, "/v1/wake").toString(Charsets.UTF_8))
    if (!manifest.optBoolean("ready")) throw HubLink.Failure("The hub has no wake models yet.")
    val files = manifest.getJSONObject("files")
    val dir = dir(context)
    // Every changed file comes down first; only a complete set replaces the old one, with its thresholds.
    val fresh = ArrayList<String>()
    for (name in files.keys()) {
      if (name.contains('/')) continue
      val want = files.getJSONObject(name).optString("sha256")
      val target = File(dir, name)
      if (target.isFile && sha(target.readBytes()) == want) continue
      val data = HubLink.getBytes(context, "/v1/wake/$name", readMs = 60_000)
      if (sha(data) != want) throw HubLink.Failure("A wake model came over broken.")
      File(dir, "$name.part").writeBytes(data)
      fresh.add(name)
    }
    for (name in fresh) {
      if (!File(dir, "$name.part").renameTo(File(dir, name))) throw HubLink.Failure("Could not keep the wake models.")
    }
    var changed = fresh.isNotEmpty()
    val kept = File(dir, KEPT)
    val text = manifest.toString()
    if (!kept.isFile || kept.readText() != text) {
      kept.writeText(text)
      changed = true
    }
    return changed
  }

  private fun sha(data: ByteArray) =
    MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }
}
