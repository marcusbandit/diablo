package com.marcusrosado.diablo.phone

import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.content.pm.ApplicationInfo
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
            runCatching { ContextCompat.startForegroundService(context, service) }
            work?.enqueueUniquePeriodicWork(CHECK, ExistingPeriodicWorkPolicy.KEEP, PeriodicWorkRequestBuilder<Check>(15, TimeUnit.MINUTES).build())
        } else {
            context.stopService(service)
            work?.cancelUniqueWork(CHECK)
        }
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
        val out = runCatching { Intents.fire(Marked(context), spec) }.getOrElse { Intents.Outcome(false, it.message ?: it.javaClass.simpleName) }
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

private class Marked(base: Context) : ContextWrapper(base) {
    private val info by lazy { ApplicationInfo(base.applicationInfo).apply { icon = R.drawable.ic_stat_diablo } }
    override fun getApplicationInfo(): ApplicationInfo = info
}

class Woken : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) Alerts.follow(context)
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
