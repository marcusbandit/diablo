package com.marcusrosado.diablo.assist

import android.content.Context
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Where his voice comes out: the loudspeaker or the quiet earpiece, whichever he chose with the
 * speaker button on the voice page, kept on the device and on by default. Headphones, wired,
 * Bluetooth or USB, win over both, and with none connected the choice is asked of the sound itself
 * (a preferred device on its player) so nothing else the phone does, a mic open for his next line
 * included, moves it back to the earpiece.
 */
object Route {
  private const val PREFS = "diablo-assist"
  private const val KEY = "speaker"

  private val main = Handler(Looper.getMainLooper())
  private val changed = CopyOnWriteArrayList<() -> Unit>()

  /** The application context, for sounds played with none at hand (the chimes). */
  @Volatile var app: Context? = null
    private set

  fun attach(context: Context) {
    if (app == null) app = context.applicationContext
  }

  /** On: his voice comes from the loudspeaker. Off: from the earpiece. */
  fun speaker(context: Context): Boolean =
    context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(KEY, true)

  /** Kept at once, and every sound playing now moves to the new place. */
  fun setSpeaker(context: Context, on: Boolean) {
    attach(context)
    context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(KEY, on).apply()
    main.post { changed.forEach { it() } }
  }

  /** Whether a pair of headphones, or anything else worn or plugged in, is the phone's output now. */
  fun headphones(outputs: List<AudioDeviceInfo>): Boolean = outputs.any { it.type in worn() }

  /**
   * The device to ask a sound to play on, or null to leave it to the phone: always null while
   * headphones are connected, so they win, and when the phone has no such speaker.
   */
  fun device(context: Context?): AudioDeviceInfo? {
    val at = context ?: app ?: return null
    val manager = at.getSystemService(AudioManager::class.java) ?: return null
    val outputs = manager.getDevices(AudioManager.GET_DEVICES_OUTPUTS).toList()
    if (headphones(outputs)) return null
    val want = if (speaker(at)) AudioDeviceInfo.TYPE_BUILTIN_SPEAKER else AudioDeviceInfo.TYPE_BUILTIN_EARPIECE
    return outputs.firstOrNull { it.type == want }
  }

  /**
   * Calls apply now and again whenever the choice flips or headphones come or go, until the
   * returned function is called. Main thread only.
   */
  fun follow(context: Context, apply: () -> Unit): () -> Unit {
    attach(context)
    val manager = context.getSystemService(AudioManager::class.java)
    val devices = object : AudioDeviceCallback() {
      override fun onAudioDevicesAdded(added: Array<out AudioDeviceInfo>) = apply()
      override fun onAudioDevicesRemoved(removed: Array<out AudioDeviceInfo>) = apply()
    }
    changed.add(apply)
    manager?.registerAudioDeviceCallback(devices, main)
    return {
      changed.remove(apply)
      manager?.unregisterAudioDeviceCallback(devices)
    }
  }

  private fun worn(): Set<Int> {
    val types = mutableSetOf(
      AudioDeviceInfo.TYPE_WIRED_HEADSET,
      AudioDeviceInfo.TYPE_WIRED_HEADPHONES,
      AudioDeviceInfo.TYPE_BLUETOOTH_A2DP,
      AudioDeviceInfo.TYPE_BLUETOOTH_SCO,
      AudioDeviceInfo.TYPE_USB_HEADSET,
      AudioDeviceInfo.TYPE_USB_DEVICE,
      AudioDeviceInfo.TYPE_HEARING_AID,
      AudioDeviceInfo.TYPE_LINE_ANALOG,
      AudioDeviceInfo.TYPE_LINE_DIGITAL,
    )
    if (Build.VERSION.SDK_INT >= 31) types.add(AudioDeviceInfo.TYPE_BLE_HEADSET)
    if (Build.VERSION.SDK_INT >= 33) types.add(AudioDeviceInfo.TYPE_BLE_BROADCAST)
    return types
  }
}
