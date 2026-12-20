package com.marcusrosado.diablo.phone

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.util.Log
import org.json.JSONObject

private const val CHANNEL = "diablo-reminders"
private const val NOTE_ID = 6101
private const val TAG = "DiabloPhone"
private const val NOT_DONE = "Could not update this reminder."

data class ReminderNote(val question: String, val title: String, val text: String, val choices: List<String>)

object Reminders {
  fun show(context: Context, note: ReminderNote, failed: Boolean = false): Intents.Outcome {
    val nm = context.getSystemService(NotificationManager::class.java) ?: return Intents.Outcome(false, "no notification service")
    if (!nm.areNotificationsEnabled()) return Intents.Outcome(false, "notifications are off for the app")
    if (nm.getNotificationChannel(CHANNEL) == null) {
      nm.createNotificationChannel(NotificationChannel(CHANNEL, "Reminders", NotificationManager.IMPORTANCE_HIGH))
    }
    if (nm.getNotificationChannel(CHANNEL)?.importance == NotificationManager.IMPORTANCE_NONE) {
      return Intents.Outcome(false, "the reminder notifications are turned off")
    }
    val text = if (failed) "${note.text}\n$NOT_DONE" else note.text
    val launch = context.packageManager.getLaunchIntentForPackage(context.packageName)
      ?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)
    val open = launch?.let { PendingIntent.getActivity(context, NOTE_ID, it, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT) }
    val built = Notification.Builder(context, CHANNEL)
      .setSmallIcon(context.applicationInfo.icon)
      .setContentTitle(note.title)
      .setContentText(if (failed) NOT_DONE else note.text)
      .setStyle(Notification.BigTextStyle().bigText(text))
      .setAutoCancel(true)
      .setOnlyAlertOnce(true)
      .setCategory(Notification.CATEGORY_REMINDER)
      .apply { if (open != null) setContentIntent(open) }
    note.choices.forEachIndexed { index, label ->
      built.addAction(Notification.Action.Builder(null, label, action(context, note, index)).build())
    }
    return try {
      nm.notify(note.question, NOTE_ID, built.build())
      Intents.Outcome(true, "shown")
    } catch (_: SecurityException) {
      Intents.Outcome(false, "notifications are not allowed")
    }
  }

  fun drop(context: Context, question: String) {
    context.getSystemService(NotificationManager::class.java)?.cancel(question, NOTE_ID)
  }

  fun prune(context: Context) {
    val nm = context.getSystemService(NotificationManager::class.java) ?: return
    val shown = nm.activeNotifications.filter { it.id == NOTE_ID }.mapNotNull { it.tag }
    if (shown.isEmpty()) return
    val list = JSONObject(PhoneLink.request(context, "GET", "/v1/questions")).optJSONArray("questions") ?: return
    val open = (0 until list.length()).mapNotNull { list.optJSONObject(it)?.optString("id") }.toSet()
    shown.filterNot { it in open }.forEach { drop(context, it) }
  }

  private fun action(context: Context, note: ReminderNote, index: Int): PendingIntent {
    val intent = Intent(context, ReminderActions::class.java)
      .setData(Uri.parse("diablo-reminder://${note.question}/$index"))
      .putExtra("question", note.question)
      .putExtra("choice", index)
      .putExtra("title", note.title)
      .putExtra("text", note.text)
      .putExtra("choices", note.choices.toTypedArray())
    return PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
  }
}

class ReminderActions : BroadcastReceiver() {
  override fun onReceive(context: Context, intent: Intent) {
    val question = intent.getStringExtra("question") ?: return
    val choice = intent.getIntExtra("choice", -1).takeIf { it >= 0 } ?: return
    val note = ReminderNote(
      question,
      intent.getStringExtra("title").orEmpty(),
      intent.getStringExtra("text").orEmpty(),
      intent.getStringArrayExtra("choices")?.toList().orEmpty(),
    )
    val app = context.applicationContext
    val pending = goAsync()
    Thread {
      try {
        val body = JSONObject()
          .put("choices", org.json.JSONArray().put(choice))
          .put("source", "phone")
          .put("client_id", "phone-note-$question-$choice")
        PhoneLink.request(app, "POST", "/v1/questions/$question/answer", body.toString(), readMs = 30_000)
        Reminders.drop(app, question)
      } catch (e: Exception) {
        Log.i(TAG, "reminder button did not go through: ${e.message}")
        if (e is PhoneLink.Failure && e.code in listOf(404, 409, 410)) Reminders.drop(app, question)
        else Reminders.show(app, note, failed = true)
      } finally {
        pending.finish()
      }
    }.start()
  }
}
