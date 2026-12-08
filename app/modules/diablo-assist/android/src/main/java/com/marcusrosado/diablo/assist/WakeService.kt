package com.marcusrosado.diablo.assist

import android.Manifest
import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Listens for "Diablo" and "Milim" while the phone is in a pocket or on the table, with the screen
 * off or locked. Android only lets an app hear in the background from a foreground service of the
 * microphone type, which must show a notification for as long as it runs; this is that service.
 *
 * It hears with the desk's own wake word models (WakeEar, WakePack). When a name wakes it, the
 * microphone is handed to Talk: on an unlocked screen through the assistant session, so his face
 * and the screen come along, otherwise straight to Talk with the screen as it is. It stops
 * hearing while Talk listens, thinks or speaks, and goes back to listening when he is done.
 */
class WakeService : Service() {
  private val ui = Handler(Looper.getMainLooper())
  private val lock = Object()
  @Volatile private var running = false
  @Volatile private var paused = false
  private var thread: Thread? = null
  private var wakeLock: PowerManager.WakeLock? = null
  private val resume = Runnable { setPaused(false) }

  private val watch: (Talk.Now) -> Unit = { now ->
    val busy = now.phase == Talk.Phase.LISTENING || now.phase == Talk.Phase.THINKING || now.phase == Talk.Phase.SPEAKING
    ui.removeCallbacks(resume)
    if (busy) setPaused(true) else if (paused) ui.postDelayed(resume, RESUME_MS)
  }

  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent?.action == ACTION_STOP) {
      setEnabled(this, false)
      stopSelf()
      return START_NOT_STICKY
    }
    if (!enabled(this) || checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
      stopSelf()
      return START_NOT_STICKY
    }
    try {
      startForeground(NOTE, note(Status.STARTING), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
    } catch (e: Exception) {
      Log.w(TAG, "could not hear in the background", e)
      status = Status.BLOCKED
      stopSelf()
      return START_NOT_STICKY
    }
    feedFile = intent?.getStringExtra(EXTRA_FEED)?.takeIf { debuggable() }
    if (!running) {
      running = true
      Talk.listen(watch)
      thread = Thread { loop() }.apply {
        name = "diablo-wake"
        start()
      }
    }
    return START_STICKY
  }

  override fun onDestroy() {
    running = false
    Talk.unlisten(watch)
    ui.removeCallbacks(resume)
    synchronized(lock) { lock.notifyAll() }
    thread = null
    holdAwake(false)
    status = Status.OFF
    super.onDestroy()
  }

  private fun debuggable() = applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0

  @Volatile private var feedFile: String? = null

  private fun setPaused(on: Boolean) {
    paused = on
    if (!on) synchronized(lock) { lock.notifyAll() }
  }

  private fun show(next: Status) {
    if (status == next) return
    status = next
    getSystemService(NotificationManager::class.java)?.notify(NOTE, note(next))
  }

  private fun loop() {
    var ear: WakeEar? = null
    var fetched = 0L
    try {
      while (running) {
        val stale = System.currentTimeMillis() - fetched > REFRESH_MS
        if (ear == null || stale) {
          val changed = try {
            WakePack.refresh(this).also { fetched = System.currentTimeMillis() }
          } catch (e: Exception) {
            Log.i(TAG, "wake models not refreshed: ${e.message}")
            fetched = System.currentTimeMillis() - REFRESH_MS + RETRY_MS
            false
          }
          if (changed || ear == null) {
            ear?.close()
            ear = if (WakePack.ready(this)) WakeEar(WakePack.dir(this), WakePack.words(this)) else null
          }
          if (ear == null) {
            show(Status.NO_MODELS)
            synchronized(lock) { lock.wait(RETRY_MS) }
            continue
          }
        }
        hear(ear)
      }
    } catch (e: Exception) {
      Log.e(TAG, "the wake word stopped", e)
      show(Status.TROUBLE)
    } finally {
      ear?.close()
      holdAwake(false)
    }
  }

  /** Hears until a name wakes him, he is paused, or the models are due a refresh. */
  @Suppress("MissingPermission")
  private fun hear(ear: WakeEar) {
    if (paused) {
      holdAwake(false)
      show(Status.PAUSED)
      val since = System.currentTimeMillis()
      synchronized(lock) {
        while (running && paused) {
          lock.wait(1000)
          // A wake that never turned into a listen must not leave him deaf.
          if (!Talk.busy && Talk.now.phase != Talk.Phase.LISTENING && System.currentTimeMillis() - since > STUCK_MS) paused = false
        }
      }
      return
    }
    feedFile?.let { path ->
      feedFile = null
      feed(ear, path)
      return
    }
    val size = maxOf(AudioRecord.getMinBufferSize(WakeEar.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), WakeEar.CHUNK * 4)
    val rec = try {
      AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, WakeEar.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, size)
    } catch (e: Exception) {
      null
    }
    if (rec == null || rec.state != AudioRecord.STATE_INITIALIZED) {
      rec?.release()
      show(Status.NO_MIC)
      synchronized(lock) { lock.wait(RETRY_MIC_MS) }
      return
    }
    holdAwake(true)
    ear.reset()
    val started = System.currentTimeMillis()
    val chunk = ShortArray(WakeEar.CHUNK)
    try {
      rec.startRecording()
      show(Status.LISTENING)
      while (running && !paused && System.currentTimeMillis() - started < REFRESH_MS) {
        var got = 0
        while (got < chunk.size && running && !paused) {
          val n = rec.read(chunk, got, chunk.size - got)
          if (n <= 0) {
            show(Status.NO_MIC)
            synchronized(lock) { lock.wait(RETRY_MIC_MS) }
            return
          }
          got += n
        }
        if (got < chunk.size) break
        val name = ear.feed(chunk) ?: continue
        paused = true
        ui.post { woke(name) }
        break
      }
    } finally {
      try {
        rec.stop()
      } catch (_: IllegalStateException) {
        // Never started.
      }
      rec.release()
    }
  }

  /** A debug build hears a wav from a file instead of the microphone, to test the models. */
  private fun feed(ear: WakeEar, path: String) {
    val pcm = try {
      readWav(File(path))
    } catch (e: Exception) {
      Log.w(TAG, "feed: could not read $path: ${e.message}")
      return
    }
    ear.reset()
    var peak = 0f
    var i = 0
    while (i + WakeEar.CHUNK <= pcm.size) {
      val name = ear.feed(pcm.copyOfRange(i, i + WakeEar.CHUNK))
      peak = maxOf(peak, ear.level)
      if (name != null) {
        Log.i(TAG, "feed: $name woke at ${i * 1000 / WakeEar.RATE} ms")
        paused = true
        ui.post { woke(name) }
        return
      }
      i += WakeEar.CHUNK
    }
    Log.i(TAG, "feed: no wake, nearest ${"%.3f".format(peak)} of a threshold")
  }

  private fun readWav(file: File): ShortArray {
    RandomAccessFile(file, "r").use { f ->
      val bytes = ByteArray(f.length().toInt())
      f.readFully(bytes)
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
    }
    throw IllegalArgumentException("no data chunk")
  }

  /** His name was heard: hand the microphone to Talk, on screen when the phone is open. */
  private fun woke(name: String) {
    Log.i(TAG, "woke by $name")
    val power = getSystemService(PowerManager::class.java)
    val keys = getSystemService(KeyguardManager::class.java)
    val open = power?.isInteractive == true && keys?.isKeyguardLocked != true
    if (open && DiabloAssistService.reopen(type = false, listen = true, persona = name)) return
    val app = applicationContext
    Talk.begin(name)
    Talk.again = { Talk.hear(app) }
    Talk.hear(app)
  }

  private fun holdAwake(on: Boolean) {
    if (on) {
      if (wakeLock?.isHeld == true) return
      wakeLock = getSystemService(PowerManager::class.java)
        ?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "diablo:wake")
        ?.apply {
          setReferenceCounted(false)
          acquire(REFRESH_MS + 60_000)
        }
    } else {
      wakeLock?.let { if (it.isHeld) it.release() }
      wakeLock = null
    }
  }

  private fun note(state: Status): Notification {
    val manager = getSystemService(NotificationManager::class.java)
    if (manager?.getNotificationChannel(CHANNEL) == null) {
      manager?.createNotificationChannel(
        NotificationChannel(CHANNEL, Words.CHANNEL, NotificationManager.IMPORTANCE_LOW).apply { setShowBadge(false) },
      )
    }
    val open = packageManager.getLaunchIntentForPackage(packageName)?.let {
      PendingIntent.getActivity(this, 0, it, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }
    val stop = PendingIntent.getService(
      this, 1, Intent(this, WakeService::class.java).setAction(ACTION_STOP),
      PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )
    val names = WakePack.words(this).map { it.name.replaceFirstChar(Char::uppercase) }
    return Notification.Builder(this, CHANNEL)
      .setSmallIcon(applicationInfo.icon)
      .setContentTitle(Words.title(state, names))
      .setOngoing(true)
      .setShowWhen(false)
      .setCategory(Notification.CATEGORY_SERVICE)
      .setContentIntent(open)
      .addAction(Notification.Action.Builder(null, Words.STOP, stop).build())
      .build()
  }

  enum class Status { OFF, STARTING, LISTENING, PAUSED, NO_MODELS, NO_MIC, TROUBLE, BLOCKED }

  /** The words on his notification. */
  private object Words {
    const val CHANNEL = "Listening for his name"
    const val STOP = "Stop listening"

    fun title(state: Status, names: List<String>): String = when (state) {
      Status.LISTENING, Status.STARTING, Status.OFF, Status.BLOCKED -> "Say ${names.ifEmpty { listOf("Diablo") }.joinToString(" or ")}"
      Status.PAUSED -> "Talking"
      Status.NO_MODELS -> "Waiting for the hub to share his ears"
      Status.NO_MIC -> "Another app has the microphone"
      Status.TROUBLE -> "Stopped listening, open the app to start again"
    }
  }

  companion object {
    private const val TAG = "DiabloWake"
    private const val PREFS = "diablo-wake"
    private const val CHANNEL = "diablo-wake"
    private const val NOTE = 7101
    private const val RESUME_MS = 700L
    private const val REFRESH_MS = 6 * 60 * 60_000L
    private const val RETRY_MS = 10 * 60_000L
    private const val RETRY_MIC_MS = 5_000L
    private const val STUCK_MS = 30_000L
    const val ACTION_STOP = "com.marcusrosado.diablo.assist.WAKE_STOP"
    const val EXTRA_FEED = "feed"

    @Volatile var status = Status.OFF
      private set

    fun enabled(context: Context) =
      context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("enabled", false)

    fun setEnabled(context: Context, on: Boolean) {
      context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("enabled", on).apply()
    }

    /**
     * Starts listening when it is switched on. Android allows that only while the app can be
     * seen (the app, his session or his bubble on screen); returns false when it was refused.
     */
    fun start(context: Context): Boolean {
      if (!enabled(context)) return false
      return try {
        context.startForegroundService(Intent(context, WakeService::class.java))
        true
      } catch (e: Exception) {
        Log.w(TAG, "not allowed to start listening now", e)
        status = Status.BLOCKED
        false
      }
    }

    fun stop(context: Context) {
      context.stopService(Intent(context, WakeService::class.java))
    }
  }
}
