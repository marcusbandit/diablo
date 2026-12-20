package com.marcusrosado.diablo.assist

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.util.Log
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * Plays a 16 kHz wav through the phone's speech model (PhoneModel) at the pace of speech, to see what it
 * writes down, how late, and whether it tidies a mistake. Only adb can send it: the receiver needs the DUMP
 * permission, which the shell holds and apps cannot get. The app has to be in front, where the model may run.
 *
 *   adb shell am broadcast -n <package>/com.marcusrosado.diablo.assist.HearProbe --es wav <path> --es hear ja-JP
 *
 * The wav lives in the app's own external files folder. What it wrote goes to the log under DiabloHear.
 */
class HearProbe : BroadcastReceiver() {
  override fun onReceive(context: Context, intent: Intent) {
    val name = File(intent.getStringExtra("wav") ?: return).name
    val language = intent.getStringExtra("hear") ?: "ja-JP"
    val app = context.applicationContext
    val file = File(app.getExternalFilesDir(null) ?: return, name)
    Thread {
      val pipe = ParcelFileDescriptor.createPipe()
      val over = CountDownLatch(1)
      var ended = 0L
      fun since() = if (ended == 0L) "while he talks" else "${SystemClock.elapsedRealtime() - ended} ms after the end"
      val model = PhoneModel(app, language, shown = { settled, live ->
        Log.i(TAG, "$name $language ${since()}: [$settled] $live")
      }, gone = { why ->
        Log.i(TAG, "$name $language: not used, $why")
        over.countDown()
      })
      try {
        model.start(pipe[0])
        ParcelFileDescriptor.AutoCloseOutputStream(pipe[1]).use { out ->
          val pcm = file.readBytes().drop(44).toByteArray()
          for (at in pcm.indices step FRAME) {
            if (over.count == 0L) break
            out.write(pcm, at, minOf(FRAME, pcm.size - at))
            Thread.sleep(FRAME_MS)
          }
        }
        ended = SystemClock.elapsedRealtime()
        over.await(LAST_WORDS_S, TimeUnit.SECONDS)
      } catch (e: Exception) {
        Log.w(TAG, "$name failed", e)
      } finally {
        model.close()
      }
    }.start()
  }

  companion object {
    private const val TAG = "DiabloHear"
    private const val FRAME = 640
    private const val FRAME_MS = 20L
    private const val LAST_WORDS_S = 6L
  }
}
