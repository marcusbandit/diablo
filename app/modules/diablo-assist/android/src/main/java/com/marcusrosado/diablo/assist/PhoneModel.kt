package com.marcusrosado.diablo.assist

import android.content.Context
import android.net.ConnectivityManager
import android.os.Handler
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.util.Log
import com.google.mlkit.genai.common.DownloadStatus
import com.google.mlkit.genai.common.FeatureStatus
import com.google.mlkit.genai.common.audio.AudioSource
import com.google.mlkit.genai.speechrecognition.SpeechRecognition
import com.google.mlkit.genai.speechrecognition.SpeechRecognizer
import com.google.mlkit.genai.speechrecognition.SpeechRecognizerOptions
import com.google.mlkit.genai.speechrecognition.SpeechRecognizerResponse
import com.google.mlkit.genai.speechrecognition.speechRecognizerOptions
import com.google.mlkit.genai.speechrecognition.speechRecognizerRequest
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.util.Locale

/**
 * Google's speech model on the phone itself (ML Kit, advanced mode), for his words in practice as he
 * says them. Whether it tidies what he says could not be checked, so its words are only shown, and stand in
 * for his answer only when no hub could write the clip down (docs/stt.md).
 *
 * It reads the pipe the recording writes into. shown gets what it has settled and its guess at the rest;
 * gone says it cannot be used now. Both come on the main thread, and neither after close().
 */
internal class PhoneModel(
  context: Context,
  private val language: String,
  private val shown: (settled: String, live: String) -> Unit,
  private val gone: (why: String) -> Unit,
) {
  private val app = context.applicationContext
  private val main = Handler(Looper.getMainLooper())
  private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
  @Volatile private var client: SpeechRecognizer? = null
  @Volatile private var closed = false

  /** Starts on the reading end of a pipe, which is closed with it. */
  fun start(source: ParcelFileDescriptor) {
    scope.launch {
      try {
        val made = SpeechRecognition.getClient(speechRecognizerOptions {
          locale = Locale.forLanguageTag(language)
          preferredMode = SpeechRecognizerOptions.Mode.MODE_ADVANCED
        })
        client = made
        val status = made.checkStatus()
        if (status != FeatureStatus.AVAILABLE) {
          if (status == FeatureStatus.DOWNLOADABLE) fetch(app, language)
          throw Away(if (status == FeatureStatus.UNAVAILABLE) "unavailable" else "not downloaded yet", REST_MS)
        }
        var settled = ""
        made.startRecognition(speechRecognizerRequest { audioSource = AudioSource.fromPfd(source, AudioSource.Mode.STREAMING) }).collect { got ->
          when (got) {
            is SpeechRecognizerResponse.PartialTextResponse -> tell { shown(settled, got.text.trim()) }
            is SpeechRecognizerResponse.FinalTextResponse -> {
              settled = listOf(settled, got.text.trim()).filter { it.isNotEmpty() }.joinToString(" ")
              val now = settled
              tell { shown(now, "") }
            }
            is SpeechRecognizerResponse.ErrorResponse -> throw Away("error ${got.e.errorCode}", SHORT_REST_MS)
            else -> Unit
          }
        }
      } catch (e: Throwable) {
        if (closed) return@launch
        val away = e as? Away
        restUntil = SystemClock.elapsedRealtime() + (away?.rest ?: SHORT_REST_MS)
        Log.i(TAG, "the phone's speech model is not used: ${away?.message ?: e.javaClass.simpleName}", e.takeIf { away == null })
        tell { gone(away?.message ?: e.javaClass.simpleName) }
      } finally {
        release()
      }
    }
  }

  private fun tell(what: () -> Unit) = main.post { if (!closed) what() }

  fun close() {
    if (closed) return
    closed = true
    scope.cancel()
    release()
  }

  private fun release() {
    try {
      client?.close()
    } catch (_: Exception) {
      // Already gone.
    }
  }

  private class Away(message: String, val rest: Long) : Exception(message)

  companion object {
    const val NAME = "mlkit-advanced"
    private const val TAG = "DiabloTalk"
    private const val REST_MS = 10 * 60_000L
    private const val SHORT_REST_MS = 60_000L
    @Volatile private var restUntil = 0L
    private var fetching: Job? = null

    /** Whether it is worth a try now: one that just said no is left alone for a while. */
    fun awake() = SystemClock.elapsedRealtime() >= restUntil

    /** Has the model come down, once at a time and never over a connection that costs him. */
    @Synchronized
    private fun fetch(app: Context, language: String) {
      if (fetching?.isActive == true || app.getSystemService(ConnectivityManager::class.java)?.isActiveNetworkMetered != false) return
      fetching = CoroutineScope(SupervisorJob() + Dispatchers.Default).launch {
        try {
          SpeechRecognition.getClient(speechRecognizerOptions {
            locale = Locale.forLanguageTag(language)
            preferredMode = SpeechRecognizerOptions.Mode.MODE_ADVANCED
          }).use { client ->
            client.download().collect { if (it is DownloadStatus.DownloadCompleted) restUntil = 0L }
          }
        } catch (e: Exception) {
          Log.i(TAG, "the phone's speech model did not come down: ${e.javaClass.simpleName}")
        }
      }
    }
  }
}
