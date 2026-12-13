package com.marcusrosado.diablo.assist

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import android.os.PowerManager
import android.util.Log

/**
 * Keeps the app running from the moment a line is sent until its reply has been read aloud, so both
 * still happen with the screen off or another app in front. Android lets it start only while the app
 * can be seen, which is when a line is sent. Its notification stops the reading.
 */
class AloudService : Service() {
  private var wakeLock: PowerManager.WakeLock? = null

  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent?.action == ACTION_STOP) {
      Aloud.stop(this)
      if (Aloud.phase == Aloud.Phase.IDLE) stopSelf()
      return START_NOT_STICKY
    }
    if (Aloud.phase == Aloud.Phase.IDLE) {
      stopSelf()
      return START_NOT_STICKY
    }
    try {
      startForeground(NOTE, note(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
      up = this
      holdAwake()
    } catch (e: Exception) {
      Log.w(TAG, "could not stay up for the reply", e)
      stopSelf()
    }
    return START_NOT_STICKY
  }

  override fun onDestroy() {
    if (up === this) up = null
    wakeLock?.let { if (it.isHeld) it.release() }
    wakeLock = null
    super.onDestroy()
  }

  private fun holdAwake() {
    if (wakeLock == null) {
      wakeLock = getSystemService(PowerManager::class.java)
        ?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "diablo:aloud")
        ?.apply { setReferenceCounted(false) }
    }
    wakeLock?.acquire(AWAKE_MS)
  }

  private fun note(): Notification {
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
      this, 1, Intent(this, AloudService::class.java).setAction(ACTION_STOP),
      PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )
    return Notification.Builder(this, CHANNEL)
      .setSmallIcon(applicationInfo.icon)
      .setContentTitle(if (Aloud.speaking) Words.SPEAKING else Words.WAITING)
      .setOngoing(true)
      .setShowWhen(false)
      .setCategory(Notification.CATEGORY_SERVICE)
      .setContentIntent(open)
      .addAction(Notification.Action.Builder(null, Words.STOP, stop).build())
      .build()
  }

  /** The words on its notification. */
  private object Words {
    const val CHANNEL = "Spoken replies"
    const val WAITING = "Preparing reply"
    const val SPEAKING = "Reading reply aloud"
    const val STOP = "Stop reading"
  }

  companion object {
    private const val TAG = "DiabloAloud"
    private const val CHANNEL = "diablo-aloud"
    private const val NOTE = 7102
    private const val AWAKE_MS = 25 * 60_000L
    private const val ACTION_STOP = "com.marcusrosado.diablo.assist.ALOUD_STOP"

    private var up: AloudService? = null

    /** Starts it, or brings its notification up to date and its time awake back to full. Refused behind another app, it only means no promise there. */
    fun show(context: Context) {
      up?.let {
        it.holdAwake()
        it.getSystemService(NotificationManager::class.java)?.notify(NOTE, it.note())
        return
      }
      try {
        context.startService(Intent(context, AloudService::class.java))
      } catch (e: Exception) {
        Log.i(TAG, "not allowed to stay up now: ${e.message}")
      }
    }

    /** One still starting sees there is nothing to do and ends itself. */
    fun stop() {
      up?.stopSelf()
      up = null
    }
  }
}
