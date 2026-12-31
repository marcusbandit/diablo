package com.marcusrosado.diablo.app

import android.app.Application
import android.content.Context
import android.content.pm.ApplicationInfo
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.ProcessLifecycleOwner
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.marcusrosado.diablo.app.chat.Answers
import com.marcusrosado.diablo.app.chat.Drafts
import com.marcusrosado.diablo.app.chat.Ear
import com.marcusrosado.diablo.app.groceries.Basket
import com.marcusrosado.diablo.app.japanese.Lesson
import com.marcusrosado.diablo.app.japanese.Voice
import com.marcusrosado.diablo.app.meals.Kitchen
import com.marcusrosado.diablo.app.ui.S
import com.marcusrosado.diablo.assist.Aloud
import com.marcusrosado.diablo.assist.HubLink
import com.marcusrosado.diablo.phone.Alerts
import com.marcusrosado.diablo.phone.R as PhoneR
import com.marcusrosado.diablo.phone.PhoneLink
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.EngineOptions
import com.marcusrosado.diablo.core.engine.FileDisk
import com.marcusrosado.diablo.core.engine.ReadAloud
import java.io.File
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.MainScope

class Diablo(val engine: Engine, val drafts: Drafts, val choices: Choices, val ear: Ear, voice: Voice) {
    private val scope = MainScope()
    val rooms = Rooms(engine)
    val answers = Answers(engine, scope)
    val kitchen = Kitchen(engine, rooms, scope)
    val basket = Basket(engine, rooms, scope)
    val lesson = Lesson(engine, rooms, choices, ear, voice, scope)
}

class DiabloApp : Application() {
    val diablo: Diablo by lazy { make(this) }
    private val marked by lazy { ApplicationInfo(super.getApplicationInfo()).apply { icon = PhoneR.drawable.ic_stat_diablo } }

    override fun getApplicationInfo(): ApplicationInfo = marked

    override fun onCreate() {
        super.onCreate()
        diablo.engine.start()
        ProcessLifecycleOwner.get().lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onStart(owner: LifecycleOwner) = diablo.engine.setForeground(true)
            override fun onStop(owner: LifecycleOwner) = diablo.engine.setForeground(false)
        })
    }

    companion object {
        fun of(context: Context): Diablo = (context.applicationContext as DiabloApp).diablo

        private fun make(app: Application): Diablo {
            val home = File(app.filesDir, "hub")
            val choices = Choices(app)
            val main = Handler(Looper.getMainLooper())
            val name = Settings.Global.getString(app.contentResolver, Settings.Global.DEVICE_NAME)?.ifBlank { null } ?: Build.MODEL
            val aloud = object : ReadAloud {
                override val on get() = choices.aloud.value
                override fun waiting(on: Boolean) {
                    main.post { Aloud.waiting(app, on) }
                }

                override fun say(id: Long, text: String, persona: String?, asked: Double) {
                    main.post { Aloud.say(app, Aloud.Reply(id, text, persona, (asked * 1000).toLong())) }
                }
            }
            val engine = Engine(
                EngineOptions(
                    disk = FileDisk(File(home, "store")), secrets = Vault(app), deviceName = "$name native", files = home, aloud = aloud,
                    linked = { hubs, token ->
                        HubLink.save(app, hubs, token)
                        PhoneLink.save(app, hubs, token)
                        main.post { Alerts.follow(app) }
                    }, later = { left -> Deliver.plan(app, left) }, notSent = S.Chat.notSent,
                ),
            )
            return Diablo(engine, Drafts(app, engine, home), choices, Ear(app), Voice(app))
        }
    }
}

class Deliver(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val sent = DiabloApp.of(applicationContext).engine.deliver(8 * 60_000L)
        return if (sent) Result.success() else Result.retry()
    }

    companion object {
        private const val NAME = "deliver"

        fun plan(context: Context, left: Boolean) {
            val work = WorkManager.getInstance(context)
            if (!left) return
            val job = OneTimeWorkRequestBuilder<Deliver>().setConstraints(Constraints(requiredNetworkType = NetworkType.CONNECTED)).setInitialDelay(5, TimeUnit.SECONDS).build()
            work.enqueueUniqueWork(NAME, ExistingWorkPolicy.KEEP, job)
        }
    }
}
