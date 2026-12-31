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
import android.os.SystemClock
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
private const val QUIET_MS = (PING_S + 60) * 1_000L

class Listener : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val poke = Channel<Unit>(Channel.CONFLATED)
    private var job: Job? = null
    @Volatile private var stream: Job? = null
    @Volatile private var heard = 0L
    @Volatile private var pair: Any? = null
    private var shown = false

    val fresh: Boolean get() = heard > 0 && SystemClock.elapsedRealtime() - heard < QUIET_MS

    private fun hear() {
        heard = SystemClock.elapsedRealtime()
    }

    private fun paired() = PhoneLink.hubs(this) to PhoneLink.token(this)

    fun look() {
        val before = pair
        if (before != null && before != paired() || heard > 0 && !fresh) stream?.cancel()
        poke.trySend(Unit)
    }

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
        if (shown) live = this
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!shown || !Alerts.wanted(this)) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (job?.isActive == true) look() else job = scope.launch { listen() }
        return START_STICKY
    }

    override fun onDestroy() {
        if (live === this) live = null
        runCatching { getSystemService(ConnectivityManager::class.java)?.unregisterNetworkCallback(network) }
        scope.cancel()
        super.onDestroy()
    }

    private suspend fun listen() {
        var wait = FIRST_MS
        while (Alerts.wanted(this)) {
            val now = paired()
            pair = now
            for (base in now.first) {
                hear()
                val one = scope.launch {
                    try {
                        Hub(base, now.second).events(PING_S, ::hear, words = false, onOpen = {
                            wait = FIRST_MS
                            Alerts.rouse(this@Listener, LOOK_MS)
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
                if (paired() != now) break
            }
            heard = 0
            if (wait == FIRST_MS) Alerts.hold(this, wait + CONNECT_MS) else Alerts.rouse(this, wait)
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
        val wake = Alerts.hold(this, HOLD_MS)
        try {
            run()
        } catch (e: Exception) {
            Log.i("DiabloPhone", "event not handled: ${e.message}")
        } finally {
            if (wake.isHeld) wake.release()
        }
    }

    companion object {
        @Volatile var live: Listener? = null
            private set
    }
}
