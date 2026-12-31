package com.marcusrosado.diablo.phone

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import androidx.core.app.ServiceCompat
import com.marcusrosado.diablo.core.hub.Hub
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.text
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonObject
import org.json.JSONObject

private const val CHANNEL = "diablo-listening"
private const val NOTE = 6102
private const val PING_S = 240
private const val FIRST_MS = 10_000L
private const val MOST_MS = 300_000L
private const val HOLD_MS = 30_000L

class Listener : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val poke = Channel<Unit>(Channel.CONFLATED)
    private var job: Job? = null
    @Volatile private var stream: Job? = null
    private var shown = false

    private val network = object : ConnectivityManager.NetworkCallback() {
        private var last: Network? = null

        override fun onAvailable(network: Network) {
            if (last != null && last != network) stream?.cancel()
            last = network
            poke.trySend(Unit)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        getSystemService(NotificationManager::class.java)?.createNotificationChannel(NotificationChannel(CHANNEL, "Connection", NotificationManager.IMPORTANCE_MIN).apply { setShowBadge(false) })
        val open = packageManager.getLaunchIntentForPackage(packageName)?.let { PendingIntent.getActivity(this, NOTE, it, PendingIntent.FLAG_IMMUTABLE) }
        val note = Notification.Builder(this, CHANNEL).setSmallIcon(R.drawable.ic_stat_diablo).setContentTitle("Listening for reminders").setOngoing(true).setShowWhen(false).setContentIntent(open).build()
        val type = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING else 0
        shown = runCatching { ServiceCompat.startForeground(this, NOTE, note, type) }.isSuccess
        runCatching { getSystemService(ConnectivityManager::class.java)?.registerDefaultNetworkCallback(network) }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!shown || !Alerts.wanted(this)) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (job?.isActive == true) poke.trySend(Unit) else job = scope.launch { listen() }
        return START_STICKY
    }

    override fun onDestroy() {
        runCatching { getSystemService(ConnectivityManager::class.java)?.unregisterNetworkCallback(network) }
        scope.cancel()
        super.onDestroy()
    }

    private suspend fun listen() {
        var wait = FIRST_MS
        while (Alerts.wanted(this)) {
            for (base in PhoneLink.hubs(this)) {
                val one = scope.launch {
                    try {
                        Hub(base, PhoneLink.token(this@Listener)).events(PING_S, words = false, onOpen = {
                            wait = FIRST_MS
                            scope.launch { held { Alerts.catchUp(this@Listener) } }
                        }) { event -> if (concerns(event)) scope.launch { held { on(event) } } }
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        Log.i("DiabloPhone", "listening stopped: ${e.message}")
                    }
                }
                stream = one
                one.join()
            }
            withTimeoutOrNull(wait) { poke.receive() }
            wait = (wait * 2).coerceAtMost(MOST_MS)
        }
        stopSelf()
    }

    private fun concerns(event: JsonObject) = event.text("kind") == "phone_command" || event.text("kind") == "question"

    private fun on(event: JsonObject) {
        if (event.text("kind") == "question") {
            val question = event.obj("question") ?: return
            if (question.text("state") !in listOf("pending", "superseded")) Reminders.drop(this, question.text("id"))
        } else Alerts.ring(this, event.text("id"), event.obj("spec")?.let { JSONObject(it.toString()) })
    }

    private fun held(run: () -> Unit) {
        val wake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "diablo:listener")
        wake.acquire(HOLD_MS)
        try {
            run()
        } catch (e: Exception) {
            Log.i("DiabloPhone", "event not handled: ${e.message}")
        } finally {
            if (wake.isHeld) wake.release()
        }
    }
}
