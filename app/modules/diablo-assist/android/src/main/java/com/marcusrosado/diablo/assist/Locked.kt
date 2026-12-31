package com.marcusrosado.diablo.assist

import android.app.KeyguardManager
import android.content.Context
import android.os.PowerManager

/** Whether nobody has the phone open: the screen is dark, or the lock screen is up, also while a trusted place keeps it from asking. */
internal object Locked {
  fun now(context: Context): Boolean {
    val keys = context.getSystemService(KeyguardManager::class.java)
    return of(context.getSystemService(PowerManager::class.java).isInteractive, keys.isKeyguardLocked, keys.isDeviceLocked)
  }

  fun of(interactive: Boolean, keyguard: Boolean, device: Boolean) = !interactive || keyguard || device
}
