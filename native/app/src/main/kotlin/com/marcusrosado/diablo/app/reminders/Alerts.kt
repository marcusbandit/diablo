package com.marcusrosado.diablo.app.reminders

import android.Manifest
import android.content.Context
import android.content.Intent
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.marcusrosado.diablo.phone.Alerts

class AlertSwitch(val on: Boolean, val refused: Boolean, val turnOn: () -> Unit, val turnOff: () -> Unit)

private fun settings(context: Context) {
    runCatching { context.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)) }
}

@Composable
fun rememberAlerts(): AlertSwitch {
    val context = LocalContext.current
    val activity = LocalActivity.current
    var on by remember { mutableStateOf(Alerts.chosen(context) && Alerts.allowed(context)) }
    var refused by remember { mutableStateOf(false) }
    var hoping by remember { mutableStateOf(false) }
    val look = {
        on = Alerts.chosen(context) && Alerts.allowed(context)
        if (on) refused = false
    }
    val turn = { to: Boolean ->
        Alerts.choose(context, to)
        look()
    }
    LifecycleResumeEffect(Unit) {
        if (hoping && Alerts.allowed(context)) {
            hoping = false
            turn(true)
        } else look()
        onPauseOrDispose {}
    }
    val may = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { given ->
        if (given) turn(true) else {
            refused = true
            if (Build.VERSION.SDK_INT < 33 || activity?.shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS) == false) {
                hoping = true
                settings(context)
            }
        }
    }
    return AlertSwitch(on, refused, {
        if (Alerts.allowed(context)) turn(true)
        else if (Build.VERSION.SDK_INT >= 33) may.launch(Manifest.permission.POST_NOTIFICATIONS)
        else {
            hoping = true
            settings(context)
        }
    }) {
        hoping = false
        turn(false)
    }
}
