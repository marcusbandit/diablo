package com.marcusrosado.diablo.phone

import android.app.Notification
import android.content.ComponentName
import android.content.Context
import android.os.Bundle
import android.provider.Settings
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.RemoteViews
import android.widget.TextView
import org.json.JSONArray
import org.json.JSONObject
import java.time.ZonedDateTime

/**
 * Google Maps has no way to ask about a running trip, but while it navigates it keeps a
 * notification up with the next turn, the time and distance left and the arrival time. With his
 * notification access this reads that one notification, and nothing from any other app, and
 * sends the trip to the hub while it runs (POST /v1/phone/trip). It also keeps the hub's event
 * stream open, since Android keeps a listener like this one running.
 */
class TripListener : NotificationListenerService() {
  override fun onListenerConnected() {
    PhoneLink.start(applicationContext)
    try {
      activeNotifications?.firstOrNull { isTrip(it) }?.let { seen(it) }
    } catch (_: Exception) {
    }
  }

  override fun onNotificationPosted(sbn: StatusBarNotification) {
    if (isTrip(sbn)) seen(sbn)
  }

  override fun onNotificationRemoved(sbn: StatusBarNotification) {
    if (isTrip(sbn)) Trips.ended(applicationContext, sbn.key)
  }

  private fun seen(sbn: StatusBarNotification) {
    val n = sbn.notification
    val e = n.extras ?: Bundle()
    val extra = mutableListOf<String>()
    e.getCharSequence(Notification.EXTRA_BIG_TEXT)?.let { extra.add(it.toString()) }
    e.getCharSequence(Notification.EXTRA_INFO_TEXT)?.let { extra.add(it.toString()) }
    e.getCharSequence(Notification.EXTRA_SUMMARY_TEXT)?.let { extra.add(it.toString()) }
    e.getCharSequence(Notification.EXTRA_TITLE_BIG)?.let { extra.add(it.toString()) }
    e.getCharSequenceArray(Notification.EXTRA_TEXT_LINES)?.forEach { extra.add(it.toString()) }
    @Suppress("DEPRECATION")
    listOfNotNull(n.bigContentView, n.contentView).forEach { extra.addAll(drawn(it)) }
    val trip = TripParse.parse(
      e.getCharSequence(Notification.EXTRA_TITLE)?.toString(),
      e.getCharSequence(Notification.EXTRA_TEXT)?.toString(),
      e.getCharSequence(Notification.EXTRA_SUB_TEXT)?.toString(),
      extra,
      ZonedDateTime.now(),
    ) ?: return
    val navigating = n.category == Notification.CATEGORY_NAVIGATION || trip.etaTs != null
    if (!navigating) return
    Trips.seen(applicationContext, sbn.key, sbn.packageName, trip)
  }

  /** The words a custom notification view shows, read by drawing it off screen. */
  private fun drawn(views: RemoteViews): List<String> = try {
    val root = views.apply(applicationContext, FrameLayout(applicationContext))
    val out = mutableListOf<String>()
    fun walk(v: View) {
      if (v is TextView && v.visibility == View.VISIBLE) v.text?.toString()?.trim()?.takeIf { it.isNotEmpty() }?.let(out::add)
      if (v is ViewGroup) for (i in 0 until v.childCount) walk(v.getChildAt(i))
    }
    walk(root)
    out
  } catch (_: Exception) {
    emptyList()
  }

  companion object {
    val APPS = setOf(Intents.MAPS, "com.google.android.apps.mapslite")

    fun isTrip(sbn: StatusBarNotification): Boolean {
      if (sbn.packageName !in APPS) return false
      val n = sbn.notification
      return n.category == Notification.CATEGORY_NAVIGATION || (n.flags and Notification.FLAG_ONGOING_EVENT) != 0
    }

    fun allowed(context: Context): Boolean {
      val mine = ComponentName(context, TripListener::class.java)
      val list = Settings.Secure.getString(context.contentResolver, "enabled_notification_listeners") ?: return false
      return list.split(':').any { ComponentName.unflattenFromString(it) == mine }
    }
  }
}

/** The running trip as the phone last read it, and the reports that carry it to the hub. */
object Trips {
  private const val MIN_GAP_MS = 15_000L
  private const val TURN_GAP_MS = 4_000L
  private const val DESTINATION_FRESH_MS = 30 * 60_000L

  @Volatile private var current: JSONObject? = null
  @Volatile private var key: String? = null
  @Volatile private var started = 0L
  @Volatile private var sentAt = 0L
  @Volatile private var sentKey = ""
  @Volatile private var sentNext = ""

  fun now(): JSONObject? = current

  fun seen(context: Context, notification: String, app: String, trip: TripParse.Trip) {
    val nowMs = System.currentTimeMillis()
    if (current == null) started = nowMs
    key = notification
    val p = PhoneLink.prefs(context)
    val destination = p.getString("trip_destination", null)
      ?.takeIf { nowMs - p.getLong("trip_destination_at", 0L) < DESTINATION_FRESH_MS || current != null }
    val body = JSONObject()
      .put("active", true)
      .put("app", app)
      .put("destination", destination ?: JSONObject.NULL)
      .put("eta", trip.eta ?: JSONObject.NULL)
      .put("eta_ts", trip.etaTs ?: JSONObject.NULL)
      .put("remaining_distance", trip.remainingDistance ?: JSONObject.NULL)
      .put("remaining_time", trip.remainingTime ?: JSONObject.NULL)
      .put("remaining_s", trip.remainingS ?: JSONObject.NULL)
      .put("next", trip.next ?: JSONObject.NULL)
      .put("next_distance", trip.nextDistance ?: JSONObject.NULL)
      .put("lines", JSONArray(trip.lines))
      .put("started", started / 1000)
      .put("updated", nowMs / 1000)
      .put("tz", java.util.TimeZone.getDefault().id)
    current = body
    val state = listOf(trip.eta, trip.remainingS, trip.remainingDistance, trip.next).joinToString("|")
    val next = trip.next ?: ""
    val gap = nowMs - sentAt
    val due = sentAt == 0L || (next != sentNext && gap >= TURN_GAP_MS) || (state != sentKey && gap >= MIN_GAP_MS) || gap >= 5 * 60_000L
    if (!due) return
    sentAt = nowMs
    sentKey = state
    sentNext = next
    send(context, body)
  }

  /** The trip ends only when the notification it was read from goes away. */
  fun ended(context: Context, notification: String) {
    if (notification != key) return
    val last = current ?: return
    current = null
    key = null
    sentAt = 0L
    sentKey = ""
    sentNext = ""
    PhoneLink.prefs(context).edit().remove("trip_destination").apply()
    send(context, JSONObject(last.toString()).put("active", false).put("updated", System.currentTimeMillis() / 1000))
  }

  private fun send(context: Context, body: JSONObject) {
    val text = body.toString()
    PhoneLink.later {
      try {
        PhoneLink.request(context, "POST", "/v1/phone/trip", text)
        PhoneLink.prefs(context).edit().putLong("trip_sent", System.currentTimeMillis()).remove("trip_error").apply()
      } catch (e: Exception) {
        PhoneLink.prefs(context).edit().putString("trip_error", e.message ?: "the hub did not answer").apply()
      }
    }
  }
}
