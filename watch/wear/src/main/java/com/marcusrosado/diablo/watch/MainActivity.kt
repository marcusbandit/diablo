package com.marcusrosado.diablo.watch

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.runtime.mutableIntStateOf
import androidx.wear.ambient.AmbientLifecycleObserver

class MainActivity : ComponentActivity() {
    private val model: WatchModel by viewModels()
    private val talkAsks = mutableIntStateOf(0)

    /** Dimmed, he stays on screen asleep and still, and comes back the moment the wrist turns up. */
    private val ambient = AmbientLifecycleObserver(this, object : AmbientLifecycleObserver.AmbientLifecycleCallback {
        override fun onEnterAmbient(ambientDetails: AmbientLifecycleObserver.AmbientDetails) = model.dim(true)
        override fun onExitAmbient() = model.dim(false)
    })

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        lifecycle.addObserver(ambient)
        if (savedInstanceState == null) take(intent)
        setContent {
            DiabloTheme {
                WatchApp(model, talkAsks.intValue)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        take(intent)
    }

    private fun take(intent: Intent?) {
        if (intent?.getBooleanExtra(EXTRA_TALK, false) == true) talkAsks.intValue += 1
        if (BuildConfig.DEBUG) intent?.getStringExtra(EXTRA_SEND)?.let { model.send(it) }
        intent?.data?.toString()?.let { link ->
            if (link.startsWith("diablo://pair") && !model.paired) model.pair(link)
        }
    }

    override fun onStart() {
        super.onStart()
        model.foreground(true)
        model.refresh()
    }

    override fun onStop() {
        model.endTalk()
        model.dim(false)
        model.foreground(false)
        super.onStop()
    }

    companion object {
        const val EXTRA_TALK = "talk"
        const val EXTRA_SEND = "send"

        fun talkIntent(context: android.content.Context) =
            Intent(context, MainActivity::class.java)
                .putExtra(EXTRA_TALK, true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
    }
}
