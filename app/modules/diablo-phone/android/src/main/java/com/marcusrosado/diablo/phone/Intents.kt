package com.marcusrosado.diablo.phone

import android.app.ActivityManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.os.Process
import android.os.SystemClock
import android.provider.Settings
import android.view.KeyEvent
import org.json.JSONArray
import org.json.JSONObject

/**
 * Fires an intent spec from the hub: an activity, a broadcast, a service or a media key. The spec
 * is all the phone knows, so a new app is a hub change and never an app update (docs/phone.md).
 */
object Intents {
  data class Outcome(val ok: Boolean, val detail: String)

  private const val CHANNEL = "diablo-phone-commands"
  const val MAPS = "com.google.android.apps.maps"

  private val FLAGS = mapOf(
    "NEW_TASK" to Intent.FLAG_ACTIVITY_NEW_TASK,
    "CLEAR_TOP" to Intent.FLAG_ACTIVITY_CLEAR_TOP,
    "CLEAR_TASK" to Intent.FLAG_ACTIVITY_CLEAR_TASK,
    "SINGLE_TOP" to Intent.FLAG_ACTIVITY_SINGLE_TOP,
    "NO_HISTORY" to Intent.FLAG_ACTIVITY_NO_HISTORY,
    "REORDER_TO_FRONT" to Intent.FLAG_ACTIVITY_REORDER_TO_FRONT,
    "EXCLUDE_FROM_RECENTS" to Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS,
    "NO_ANIMATION" to Intent.FLAG_ACTIVITY_NO_ANIMATION,
    "MULTIPLE_TASK" to Intent.FLAG_ACTIVITY_MULTIPLE_TASK,
    "INCLUDE_STOPPED_PACKAGES" to Intent.FLAG_INCLUDE_STOPPED_PACKAGES,
    "RECEIVER_FOREGROUND" to Intent.FLAG_RECEIVER_FOREGROUND,
  )

  private val KEYS = mapOf(
    "play_pause" to KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE,
    "play" to KeyEvent.KEYCODE_MEDIA_PLAY,
    "pause" to KeyEvent.KEYCODE_MEDIA_PAUSE,
    "next" to KeyEvent.KEYCODE_MEDIA_NEXT,
    "previous" to KeyEvent.KEYCODE_MEDIA_PREVIOUS,
    "stop" to KeyEvent.KEYCODE_MEDIA_STOP,
  )

  fun fire(context: Context, spec: JSONObject): Outcome {
    val label = spec.optString("label").ifBlank { null }
    return when (val op = spec.optString("op", "activity")) {
      "media_key" -> mediaKey(context, spec.optString("key"))
      "call" -> Calls.call(context, spec)
      "front" -> Front.read(context)
      "notify" -> notify(context, spec)
      "broadcast" -> {
        val intent = build(spec)
        if (intent.`package` == null && intent.component == null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
          context.sendBroadcast(intent)
          Outcome(true, "sent as an implicit broadcast; since Android 8 most apps only hear one that names their package")
        } else {
          context.sendBroadcast(intent)
          Outcome(true, "broadcast sent")
        }
      }
      "service" -> {
        val intent = build(spec)
        try {
          if (context.startService(intent) == null) Outcome(false, "no service on the phone matches it") else Outcome(true, "service started")
        } catch (e: IllegalStateException) {
          Outcome(false, "Android does not let a closed app's service start from the background")
        } catch (e: SecurityException) {
          Outcome(false, "the service needs a permission Diablo does not hold: ${e.message}")
        }
      }
      "activity" -> activity(context, build(spec).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), label)
      else -> Outcome(false, "unknown op $op")
    }
  }

  /** The Android intent a spec describes. */
  fun build(spec: JSONObject): Intent {
    val intent = Intent()
    spec.optString("action").ifBlank { null }?.let { intent.action = it }
    val data = spec.optString("data").ifBlank { null }?.let { Uri.parse(it) }
    val type = spec.optString("type").ifBlank { null }
    when {
      data != null && type != null -> intent.setDataAndType(data, type)
      data != null -> intent.data = data
      type != null -> intent.type = type
    }
    spec.optString("package").ifBlank { null }?.let { intent.setPackage(it) }
    spec.optString("component").ifBlank { null }?.let { name ->
      val component = ComponentName.unflattenFromString(name) ?: throw IllegalArgumentException("component must be package/class")
      intent.component = component
    }
    spec.optJSONArray("categories")?.let { list -> for (i in 0 until list.length()) intent.addCategory(list.getString(i)) }
    spec.optJSONArray("flags")?.let { list ->
      for (i in 0 until list.length()) {
        val name = list.getString(i).uppercase().removePrefix("FLAG_ACTIVITY_").removePrefix("FLAG_")
        intent.addFlags(FLAGS[name] ?: throw IllegalArgumentException("unknown flag $name"))
      }
    }
    spec.optJSONObject("extras")?.let { extras -> extras.keys().forEach { key -> putExtra(intent, key, extras.get(key)) } }
    return intent
  }

  private fun putExtra(intent: Intent, key: String, raw: Any) {
    if (raw is JSONObject && raw.has("type")) {
      val v = raw.get("value")
      when (raw.getString("type")) {
        "string" -> intent.putExtra(key, v.toString())
        "int" -> intent.putExtra(key, (v as Number).toInt())
        "long" -> intent.putExtra(key, (v as Number).toLong())
        "bool" -> intent.putExtra(key, v as Boolean)
        "double" -> intent.putExtra(key, (v as Number).toDouble())
        "float" -> intent.putExtra(key, (v as Number).toFloat())
        "uri" -> intent.putExtra(key, Uri.parse(v.toString()))
        "string_array" -> intent.putExtra(key, (v as JSONArray).let { a -> Array(a.length()) { a.getString(it) } })
        "int_array" -> intent.putExtra(key, (v as JSONArray).let { a -> IntArray(a.length()) { a.getInt(it) } })
        "int_list" -> intent.putIntegerArrayListExtra(key, (v as JSONArray).let { a -> ArrayList((0 until a.length()).map { a.getInt(it) }) })
        else -> throw IllegalArgumentException("unknown extra type ${raw.getString("type")}")
      }
      return
    }
    when (raw) {
      is Boolean -> intent.putExtra(key, raw)
      is Int -> intent.putExtra(key, raw)
      is Long -> intent.putExtra(key, raw)
      is Number -> intent.putExtra(key, raw.toDouble())
      is JSONArray -> {
        val all = (0 until raw.length()).map { raw.get(it) }
        if (all.isNotEmpty() && all.all { it is Int }) intent.putExtra(key, IntArray(all.size) { all[it] as Int })
        else intent.putExtra(key, Array(all.size) { all[it].toString() })
      }
      else -> intent.putExtra(key, raw.toString())
    }
  }

  private fun activity(context: Context, intent: Intent, label: String?): Outcome {
    val pm = context.packageManager
    val target = intent.resolveActivity(pm)
      ?: return Outcome(false, intent.`package`?.let { "$it is not installed or has no screen for this" } ?: "no app on the phone opens this")
    remember(context, intent)
    val name = appName(pm, target.packageName)
    if (foreground(context) || Settings.canDrawOverlays(context)) {
      context.startActivity(intent)
      return Outcome(true, "opened in $name")
    }
    if (!tapToOpen(context, intent, label ?: name)) {
      return Outcome(false, "Android keeps closed apps from opening screens, and Diablo's notifications are off on the phone, so nothing opened; allowing Display over other apps for Diablo next fixes it")
    }
    return Outcome(true, "Android keeps closed apps from opening screens, so it waits as a notification on the phone: one tap opens $name")
  }

  /** Where the last navigation he started goes, so the trip has a destination when Maps leaves it out. */
  private fun remember(context: Context, intent: Intent) {
    val uri = intent.data ?: return
    val place = when {
      uri.scheme == "google.navigation" -> Regex("(?:^|[?&])q=([^&]*)").find(uri.encodedSchemeSpecificPart)?.groupValues?.get(1)?.let { Uri.decode(it) }
      uri.host?.contains("google.") == true && uri.path?.startsWith("/maps/dir") == true -> uri.getQueryParameter("destination")
      else -> null
    } ?: return
    PhoneLink.prefs(context).edit().putString("trip_destination", place).putLong("trip_destination_at", System.currentTimeMillis()).apply()
  }

  private fun appName(pm: PackageManager, pkg: String): String = try {
    pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString()
  } catch (_: Exception) {
    pkg
  }

  private fun foreground(context: Context): Boolean {
    val am = context.getSystemService(ActivityManager::class.java) ?: return false
    val me = am.runningAppProcesses?.firstOrNull { it.pid == Process.myPid() } ?: return false
    return me.importance <= ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND
  }

  /** Posts the intent as a notification to tap; false when Android would not show it. */
  private fun tapToOpen(context: Context, intent: Intent, label: String): Boolean {
    val nm = context.getSystemService(NotificationManager::class.java) ?: return false
    if (!nm.areNotificationsEnabled()) return false
    if (nm.getNotificationChannel(CHANNEL) == null) {
      nm.createNotificationChannel(NotificationChannel(CHANNEL, "Diablo commands", NotificationManager.IMPORTANCE_HIGH))
    }
    if (nm.getNotificationChannel(CHANNEL)?.importance == NotificationManager.IMPORTANCE_NONE) return false
    val id = (SystemClock.elapsedRealtime() % 100_000).toInt() + 7000
    val open = PendingIntent.getActivity(context, id, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    val note = android.app.Notification.Builder(context, CHANNEL)
      .setSmallIcon(context.applicationInfo.icon)
      .setContentTitle(label)
      .setContentIntent(open)
      .setAutoCancel(true)
      .setCategory(android.app.Notification.CATEGORY_RECOMMENDATION)
      .build()
    return try {
      nm.notify(id, note)
      true
    } catch (_: SecurityException) {
      false
    }
  }

  private fun notify(context: Context, spec: JSONObject): Outcome {
    val title = spec.optString("title").ifBlank { "Diablo" }
    val text = spec.optString("text")
    val question = spec.optString("question")
    val choices = spec.optJSONArray("choices")
    if (question.isBlank() || choices == null) return Front.nudge(context, title, text)
    return Reminders.show(context, ReminderNote(question, title, text, (0 until choices.length()).map { choices.getString(it) }))
  }

  private fun mediaKey(context: Context, key: String): Outcome {
    val code = KEYS[key] ?: return Outcome(false, "unknown media key $key")
    val audio = context.getSystemService(AudioManager::class.java) ?: return Outcome(false, "no audio service")
    val now = SystemClock.uptimeMillis()
    audio.dispatchMediaKeyEvent(KeyEvent(now, now, KeyEvent.ACTION_DOWN, code, 0))
    audio.dispatchMediaKeyEvent(KeyEvent(now, now, KeyEvent.ACTION_UP, code, 0))
    return Outcome(true, "pressed ${key.replace('_', ' ')}")
  }
}
