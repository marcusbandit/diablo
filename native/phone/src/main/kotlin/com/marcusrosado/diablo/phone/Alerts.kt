package com.marcusrosado.diablo.phone

import android.app.AlarmManager
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.PowerManager
import android.os.SystemClock
import androidx.core.content.ContextCompat
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject

private const val LOOK = "com.marcusrosado.diablo.phone.LOOK"
const val LOOK_MS = 600_000L
const val CONNECT_MS = 15_000L

object Alerts {
    private const val ON = "alerts"
    private const val CHECK = "alerts"

    fun chosen(context: Context) = PhoneLink.prefs(context).getBoolean(ON, false)

    fun allowed(context: Context) = context.getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() == true

    fun wanted(context: Context) = chosen(context) && allowed(context) && PhoneLink.paired(context)

    fun choose(context: Context, on: Boolean) {
        PhoneLink.prefs(context).edit().putBoolean(ON, on).apply()
        follow(context)
    }

    fun follow(context: Context) {
        val service = Intent(context, Listener::class.java)
        val work = runCatching { WorkManager.getInstance(context) }.getOrNull()
        if (wanted(context)) {
            Listener.live?.look() ?: runCatching { ContextCompat.startForegroundService(context, service) }
            work?.enqueueUniquePeriodicWork(CHECK, ExistingPeriodicWorkPolicy.KEEP, PeriodicWorkRequestBuilder<Check>(15, TimeUnit.MINUTES).build())
        } else {
            context.stopService(service)
            work?.cancelUniqueWork(CHECK)
        }
    }

    fun hold(context: Context, ms: Long): PowerManager.WakeLock =
        context.getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "diablo:listener").apply { acquire(ms) }

    fun rouse(context: Context, ms: Long) {
        val look = PendingIntent.getBroadcast(context, 0, Intent(context, Woken::class.java).setAction(LOOK), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        context.getSystemService(AlarmManager::class.java)?.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, SystemClock.elapsedRealtime() + ms, look)
    }

    fun roused(context: Context) {
        if (!wanted(context)) return
        if (Listener.live?.fresh == true) return rouse(context, LOOK_MS)
        hold(context, CONNECT_MS)
        follow(context)
    }

    private val done = LinkedHashSet<String>()

    private fun settled(id: String) = synchronized(done) {
        done.add(id)
        if (done.size > 200) done.remove(done.first())
    }

    fun rings(spec: JSONObject?) = spec?.optString("op") == "notify"

    fun ring(context: Context, id: String, sent: JSONObject?) {
        if (id.isEmpty() || !rings(sent) || synchronized(done) { id in done }) return
        val spec = try {
            JSONObject(PhoneLink.request(context, "POST", "/v1/phone/commands/$id/claim", "{}")).optJSONObject("spec")
        } catch (_: PhoneLink.Failure) {
            return settled(id)
        }
        settled(id)
        if (spec == null || !rings(spec)) return
        val out = runCatching { Intents.fire(context.applicationContext, spec) }.getOrElse { Intents.Outcome(false, it.message ?: it.javaClass.simpleName) }
        PhoneLink.request(context, "POST", "/v1/phone/commands/$id/result", JSONObject().put("ok", out.ok).put("detail", out.detail).toString())
    }

    fun catchUp(context: Context) {
        runCatching { Reminders.prune(context) }
        runCatching {
            val list = JSONObject(PhoneLink.request(context, "GET", "/v1/phone/commands")).optJSONArray("commands") ?: return
            for (i in 0 until list.length()) list.optJSONObject(i)?.let { c -> runCatching { ring(context, c.optString("id"), c.optJSONObject("spec")) } }
        }
    }
}

class Woken : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            LOOK -> Alerts.roused(context)
            Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED -> Alerts.follow(context)
        }
    }
}

class Check(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        if (!Alerts.wanted(applicationContext)) return Result.success()
        Alerts.follow(applicationContext)
        withContext(Dispatchers.IO) { Alerts.catchUp(applicationContext) }
        return Result.success()
    }
}
