package com.marcusrosado.diablo.phone

import android.app.AppOpsManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.PowerManager
import android.os.Process
import org.json.JSONObject

/**
 * The app in front and since when, for the hub's bedtime nudge (hub/parts/phone/bedtime.py), read from
 * Android's usage events. It needs Usage access, which only he can grant in Android's settings;
 * nothing here reads what the app shows. The nudge itself is a plain notification. Before Android 9
 * there is no screen off event, so leaving the app counts as the end of its turn in front.
 */
object Front {
  private const val CHANNEL = "diablo-bedtime"
  private const val NUDGE_ID = 6100
  private const val LOOK_BACK_MS = 12 * 3600 * 1000L
  private const val RESUMED = 1
  private const val PAUSED = 2
  private const val SCREEN_OFF = 16

  fun allowed(context: Context): Boolean {
    val ops = context.getSystemService(AppOpsManager::class.java) ?: return false
    val mode = if (Build.VERSION.SDK_INT >= 29) {
      ops.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), context.packageName)
    } else {
      @Suppress("DEPRECATION")
      ops.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), context.packageName)
    }
    return mode == AppOpsManager.MODE_ALLOWED
  }

  private fun label(context: Context, pkg: String): String = try {
    val pm = context.packageManager
    pm.getApplicationLabel(pm.getApplicationInfo(pkg, PackageManager.GET_META_DATA)).toString()
  } catch (_: Exception) {
    pkg
  }

  /** The app that came to the front last and when, as JSON: screen_on, package, label, since (unix seconds). */
  fun read(context: Context): Intents.Outcome {
    if (!allowed(context)) return Intents.Outcome(false, "usage access is not allowed")
    val screenOn = context.getSystemService(PowerManager::class.java)?.isInteractive ?: false
    val usage = context.getSystemService(UsageStatsManager::class.java) ?: return Intents.Outcome(false, "no usage service")
    val now = System.currentTimeMillis()
    var pkg: String? = null
    var since = 0L
    val events = usage.queryEvents(now - LOOK_BACK_MS, now)
    val event = UsageEvents.Event()
    while (events.hasNextEvent()) {
      events.getNextEvent(event)
      when (event.eventType) {
        RESUMED -> if (event.packageName != pkg) {
          pkg = event.packageName
          since = event.timeStamp
        }
        SCREEN_OFF -> pkg = null
        PAUSED -> if (Build.VERSION.SDK_INT < 28 && event.packageName == pkg) pkg = null
      }
    }
    val out = JSONObject().put("screen_on", screenOn)
    val front = pkg
    if (front != null) out.put("package", front).put("label", label(context, front)).put("since", since / 1000.0)
    return Intents.Outcome(true, out.toString())
  }

  /** A quiet word from the hub as a notification that opens the app; false when Android would not show it. */
  fun nudge(context: Context, title: String, text: String): Intents.Outcome {
    val nm = context.getSystemService(NotificationManager::class.java) ?: return Intents.Outcome(false, "no notification service")
    if (!nm.areNotificationsEnabled()) return Intents.Outcome(false, "notifications are off for the app")
    if (nm.getNotificationChannel(CHANNEL) == null) {
      nm.createNotificationChannel(NotificationChannel(CHANNEL, "Bedtime", NotificationManager.IMPORTANCE_HIGH))
    }
    if (nm.getNotificationChannel(CHANNEL)?.importance == NotificationManager.IMPORTANCE_NONE) {
      return Intents.Outcome(false, "the bedtime notifications are turned off")
    }
    val launch = context.packageManager.getLaunchIntentForPackage(context.packageName)
      ?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)
    val open = launch?.let { PendingIntent.getActivity(context, NUDGE_ID, it, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT) }
    val note = android.app.Notification.Builder(context, CHANNEL)
      .setSmallIcon(context.applicationInfo.icon)
      .setContentTitle(title)
      .setContentText(text)
      .setStyle(android.app.Notification.BigTextStyle().bigText(text))
      .setAutoCancel(true)
      .setCategory(android.app.Notification.CATEGORY_REMINDER)
      .apply { if (open != null) setContentIntent(open) }
      .build()
    return try {
      nm.notify(NUDGE_ID, note)
      Intents.Outcome(true, "shown")
    } catch (_: SecurityException) {
      Intents.Outcome(false, "notifications are not allowed")
    }
  }
}
