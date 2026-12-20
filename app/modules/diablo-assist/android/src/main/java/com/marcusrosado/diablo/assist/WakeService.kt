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
  @Volatile private var fetched = 0L
  private var thread: Thread? = null
  private var wakeLock: PowerManager.WakeLock? = null
  private val resume = Runnable { setPaused(false) }

  private val watch: (Talk.Now) -> Unit = { giveWay() }
  private val watchAloud: (Aloud.Phase) -> Unit = { giveWay() }

  private val talking get() = Talk.busy || Talk.now.phase == Talk.Phase.LISTENING || Aloud.speaking

  /** Hears nothing while Talk has the microphone or his own voice is out, then listens again. */
  private fun giveWay() {
    ui.removeCallbacks(resume)
    if (talking) setPaused(true) else if (paused) ui.postDelayed(resume, RESUME_MS)
  }

  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent?.action == ACTION_STOP) {
      setEnabled(this, false)
      stopSelf()
      return START_NOT_STICKY
    }
    try {
      // Android ends the app when a service started this way stops before it is in the foreground.
      startForeground(NOTE, note(if (running) status else Status.STARTING), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
    } catch (e: Exception) {
      Log.w(TAG, "could not hear in the background", e)
      status = Status.BLOCKED
      stopSelf()
      return START_NOT_STICKY
    }
    if (!enabled(this) || !micAllowed(this)) {
      stopForeground(STOP_FOREGROUND_REMOVE)
      stopSelf()
      return START_NOT_STICKY
    }
    if (!running) {
      running = true
      Talk.listen(watch)
      Aloud.listen(watchAloud)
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
    Aloud.unlisten(watchAloud)
    ui.removeCallbacks(resume)
    synchronized(lock) { lock.notifyAll() }
    thread = null
    holdAwake(false)
    status = Status.OFF
    super.onDestroy()
  }

  private fun setPaused(on: Boolean) {
    paused = on
    if (!on) synchronized(lock) { lock.notifyAll() }
  }

  private fun show(next: Status) {
    if (!running || status == next) return
    status = next
    getSystemService(NotificationManager::class.java)?.notify(NOTE, note(next))
  }

  private fun loop() {
    var ear: WakeEar? = null
    fetched = 0L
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
      // The next start, from the app or his session, begins a fresh loop.
      running = false
      ear?.close()
      holdAwake(false)
    }
  }

  /** Hears until a name wakes him, he is paused, or the models are due a refresh. */
  @Suppress("MissingPermission")
  private fun hear(ear: WakeEar) {
    if (paused) {
      // The wake lock stays: a turn on a dark screen still has to think and speak.
      show(Status.PAUSED)
      val since = System.currentTimeMillis()
      synchronized(lock) {
        while (running && paused) {
          lock.wait(1000)
          // A wake that never turned into a listen must not leave him deaf.
          if (!talking && System.currentTimeMillis() - since > STUCK_MS) paused = false
        }
      }
      return
    }
    if (!running) return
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
    val chunk = ShortArray(WakeEar.CHUNK)
    try {
      rec.startRecording()
      show(Status.LISTENING)
      while (running && !paused && System.currentTimeMillis() - fetched < REFRESH_MS) {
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

  private fun woke(name: String) {
    Log.i(TAG, "woke by $name")
    answer(this, name)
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
    const val CHANNEL = "Wake by name"
    const val STOP = "Stop listening"

    fun title(state: Status, names: List<String>): String = when (state) {
      Status.LISTENING, Status.STARTING, Status.OFF, Status.BLOCKED -> "Say ${names.ifEmpty { listOf("Diablo") }.joinToString(" or ")}"
      Status.PAUSED -> "Talking"
      Status.NO_MODELS -> "Waiting for the hub"
      Status.NO_MIC -> "Another app has the microphone"
      Status.TROUBLE -> "Stopped listening. Open the app to restart."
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

    @Volatile var status = Status.OFF
      private set

    fun enabled(context: Context) =
      context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("enabled", false)

    /** He was turned on or off by hand at least once, so the den need not offer him again. */
    fun chosen(context: Context) =
      context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("chosen", false)

    fun setEnabled(context: Context, on: Boolean) {
      context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("enabled", on).putBoolean("chosen", true).apply()
    }

    private fun micAllowed(context: Context) =
      context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    /**
     * Starts listening when it is switched on. Android allows that only while the app can be
     * seen (the app, his session or his bubble on screen); returns false when it was refused.
     */
    fun start(context: Context): Boolean {
      if (!enabled(context) || !micAllowed(context)) return false
      return try {
        context.startForegroundService(Intent(context, WakeService::class.java))
        true
      } catch (e: Exception) {
        Log.w(TAG, "not allowed to start listening now", e)
        status = Status.BLOCKED
        false
      }
    }

    /** His name was heard: hand the microphone to Talk, on screen when the phone is open. */
    fun answer(context: Context, name: String) {
      val power = context.getSystemService(PowerManager::class.java)
      val keys = context.getSystemService(KeyguardManager::class.java)
      val open = power?.isInteractive == true && keys?.isKeyguardLocked != true
      if (open && DiabloAssistService.reopen(type = false, listen = true, persona = name)) return
      val app = context.applicationContext
      Talk.begin(name)
      Talk.again = { Talk.hear(app) }
      Talk.hear(app)
    }

    fun stop(context: Context) {
      context.stopService(Intent(context, WakeService::class.java))
    }
  }
}
