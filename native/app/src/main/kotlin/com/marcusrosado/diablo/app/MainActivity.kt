package com.marcusrosado.diablo.app

import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.CompositionLocalProvider
import com.marcusrosado.diablo.app.home.Home
import com.marcusrosado.diablo.app.ui.DiabloTheme
import com.marcusrosado.diablo.app.ui.Tint
import com.marcusrosado.diablo.app.ui.LocalFold
import com.marcusrosado.diablo.app.ui.rememberFold

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Tint.follow(this)
        enableEdgeToEdge(SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT))
        window.isNavigationBarContrastEnforced = false
        if (savedInstanceState == null) open(intent)
        setContent {
            DiabloTheme {
                CompositionLocalProvider(LocalDiablo provides DiabloApp.of(this), LocalFold provides rememberFold(this)) { Home() }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        open(intent)
    }

    private fun open(intent: Intent?) {
        val link = intent?.takeIf { it.action == Intent.ACTION_VIEW }?.dataString ?: return
        DiabloApp.of(this).engine.pairFrom(link, opened = true)
    }
}
