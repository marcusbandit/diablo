package com.marcusrosado.diablo.assist

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Plays a 16 kHz wav through the wake word models instead of the microphone, so the models can be
 * checked on an emulator, which has no voice to hear. Only adb can send it: the receiver needs
 * the DUMP permission, which the shell holds and apps cannot get.
 *
 *   adb shell am broadcast -n <package>/com.marcusrosado.diablo.assist.WakeProbe --es wav <path> [--ez answer true]
 *
 * The wav lives in the app's own external files folder. Every chunk's score goes to the log under
 * DiabloWake; with answer, a wake opens a turn as a real one would.
 */
class WakeProbe : BroadcastReceiver() {
  override fun onReceive(context: Context, intent: Intent) {
    val name = intent.getStringExtra("wav") ?: return
    val answer = intent.getBooleanExtra("answer", false)
    val app = context.applicationContext
    val dir = app.getExternalFilesDir(null) ?: return
    val file = File(dir, File(name).name)
    val done = goAsync()
    Thread {
      try {
        if (!WakePack.ready(app)) WakePack.refresh(app)
        val pcm = read(file)
        WakeEar(WakePack.dir(app), WakePack.words(app)).use { ear ->
          var fired: String? = null
          var i = 0
          var chunk = 0
          while (i + WakeEar.CHUNK <= pcm.size && fired == null) {
            fired = ear.feed(pcm.copyOfRange(i, i + WakeEar.CHUNK))
            Log.i(TAG, "probe chunk $chunk level ${"%.4f".format(ear.level)}")
            i += WakeEar.CHUNK
            chunk++
          }
          Log.i(TAG, "probe ${file.name}: ${fired?.let { "$it woke at chunk ${chunk - 1}" } ?: "no wake"}")
          if (fired != null && answer) Handler(Looper.getMainLooper()).post { WakeService.answer(app, fired) }
        }
      } catch (e: Exception) {
        Log.w(TAG, "probe failed", e)
      } finally {
        done.finish()
      }
    }.start()
  }

  private fun read(file: File): ShortArray {
    val bytes = file.readBytes()
    val b = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
    var at = 12
    while (at + 8 <= bytes.size) {
      val kind = String(bytes, at, 4, Charsets.US_ASCII)
      val size = b.getInt(at + 4)
      if (kind == "data") {
        val n = minOf(size, bytes.size - at - 8) / 2
        return ShortArray(n) { b.getShort(at + 8 + it * 2) }
      }
      at += 8 + size + (size and 1)
    }
    throw IllegalArgumentException("no data in ${file.name}")
  }

  companion object {
    private const val TAG = "DiabloWake"
  }
}
