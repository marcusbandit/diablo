package com.marcusrosado.diablo.health

import android.Manifest
import android.annotation.SuppressLint
import android.app.ActivityManager
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.location.Geocoder
import android.location.Location
import android.location.LocationManager
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.wifi.WifiManager
import android.os.BatteryManager
import android.os.Build
import android.os.Environment
import android.os.PowerManager
import android.os.StatFs
import android.provider.Settings
import android.telephony.TelephonyManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONArray
import org.json.JSONObject
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.concurrent.Executors
import kotlin.coroutines.resume

/** The phone as one instance: where it is, its battery, network and the rest, sent to the hub for phone_status. */
object Phone {
  private const val FINE = Manifest.permission.ACCESS_FINE_LOCATION
  private const val COARSE = Manifest.permission.ACCESS_COARSE_LOCATION
  private const val ALWAYS = Manifest.permission.ACCESS_BACKGROUND_LOCATION
  private const val FIX_WAIT_MS = 9000L
  private const val PLACE_REUSE_M = 150f

  private fun has(context: Context, permission: String) =
    context.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

  /** none, while_using or always. */
  fun locationState(context: Context): String = when {
    !has(context, FINE) && !has(context, COARSE) -> "none"
    has(context, ALWAYS) -> "always"
    else -> "while_using"
  }

  private fun provider(manager: LocationManager, context: Context): List<String> {
    val fine = has(context, FINE)
    val all = manager.getProviders(true)
    val order = buildList {
      if (Build.VERSION.SDK_INT >= 31) add(LocationManager.FUSED_PROVIDER)
      add(LocationManager.NETWORK_PROVIDER)
      if (fine) add(LocationManager.GPS_PROVIDER)
    }
    return order.filter { it in all }
  }

  @SuppressLint("MissingPermission")
  private suspend fun fix(context: Context): Location? {
    if (locationState(context) == "none") return null
    val manager = context.getSystemService(Context.LOCATION_SERVICE) as LocationManager
    val providers = try {
      provider(manager, context)
    } catch (_: Exception) {
      emptyList()
    }
    var best: Location? = null
    for (name in providers) {
      try {
        manager.getLastKnownLocation(name)?.let { if (best == null || it.time > best!!.time) best = it }
      } catch (_: Exception) {
      }
    }
    val age = best?.let { System.currentTimeMillis() - it.time } ?: Long.MAX_VALUE
    if (age < 120_000 || Build.VERSION.SDK_INT < 30 || providers.isEmpty()) return best
    val executor = Executors.newSingleThreadExecutor()
    try {
      val fresh = withTimeoutOrNull(FIX_WAIT_MS) {
        suspendCancellableCoroutine<Location?> { cont ->
          try {
            manager.getCurrentLocation(providers.first(), null, executor) { cont.resume(it) }
          } catch (_: Exception) {
            cont.resume(null)
          }
        }
      }
      return fresh ?: best
    } finally {
      executor.shutdown()
    }
  }

  private suspend fun place(context: Context, loc: Location): String? {
    if (!Geocoder.isPresent()) return null
    val p = Hub.prefs(context)
    val lastLat = Double.fromBits(p.getLong("place_lat", Double.NaN.toRawBits()))
    val lastLon = Double.fromBits(p.getLong("place_lon", Double.NaN.toRawBits()))
    val saved = p.getString("place", null)
    if (saved != null && !lastLat.isNaN()) {
      val d = FloatArray(1)
      Location.distanceBetween(lastLat, lastLon, loc.latitude, loc.longitude, d)
      if (d[0] < PLACE_REUSE_M) return saved
    }
    val text = withTimeoutOrNull(5000L) {
      withContext(Dispatchers.IO) {
        try {
          val geocoder = Geocoder(context, Locale.getDefault())
          @Suppress("DEPRECATION")
          val list = geocoder.getFromLocation(loc.latitude, loc.longitude, 1)
          val a = list?.firstOrNull() ?: return@withContext null
          listOfNotNull(a.thoroughfare ?: a.subLocality, a.locality).distinct().joinToString(", ").ifEmpty { null }
        } catch (_: Exception) {
          null
        }
      }
    }
    if (text != null) {
      p.edit().putString("place", text).putLong("place_lat", loc.latitude.toRawBits()).putLong("place_lon", loc.longitude.toRawBits()).apply()
    }
    return text ?: saved
  }

  private fun battery(context: Context): JSONObject? {
    val intent = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED)) ?: return null
    val level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
    val scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
    val status = intent.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
    val plugged = intent.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0)
    val temp = intent.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, Int.MIN_VALUE)
    val o = JSONObject()
    if (level >= 0 && scale > 0) o.put("level", (level * 100.0 / scale).toInt())
    o.put("charging", status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL)
    o.put(
      "plugged",
      when {
        plugged and BatteryManager.BATTERY_PLUGGED_WIRELESS != 0 -> "wireless"
        plugged and BatteryManager.BATTERY_PLUGGED_AC != 0 -> "ac"
        plugged and BatteryManager.BATTERY_PLUGGED_USB != 0 -> "usb"
        else -> JSONObject.NULL
      },
    )
    if (temp != Int.MIN_VALUE) o.put("temp_c", temp / 10.0)
    o.put(
      "health",
      when (intent.getIntExtra(BatteryManager.EXTRA_HEALTH, 0)) {
        BatteryManager.BATTERY_HEALTH_GOOD -> "good"
        BatteryManager.BATTERY_HEALTH_OVERHEAT -> "overheat"
        BatteryManager.BATTERY_HEALTH_DEAD -> "dead"
        BatteryManager.BATTERY_HEALTH_OVER_VOLTAGE -> "over voltage"
        BatteryManager.BATTERY_HEALTH_COLD -> "cold"
        BatteryManager.BATTERY_HEALTH_UNSPECIFIED_FAILURE -> "failure"
        else -> "unknown"
      },
    )
    o.put(
      "status",
      when (status) {
        BatteryManager.BATTERY_STATUS_CHARGING -> "charging"
        BatteryManager.BATTERY_STATUS_DISCHARGING -> "discharging"
        BatteryManager.BATTERY_STATUS_FULL -> "full"
        BatteryManager.BATTERY_STATUS_NOT_CHARGING -> "not charging"
        else -> "unknown"
      },
    )
    return o
  }

  @Suppress("DEPRECATION")
  private fun network(context: Context): JSONObject {
    val o = JSONObject()
    val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    var caps = cm.getNetworkCapabilities(cm.activeNetwork)
    if (caps != null && caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
      val under = cm.allNetworks.mapNotNull { cm.getNetworkCapabilities(it) }
        .firstOrNull { !it.hasTransport(NetworkCapabilities.TRANSPORT_VPN) && it.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) }
      if (under != null) {
        o.put("vpn", true)
        caps = under
      }
    }
    val type = when {
      caps == null -> "none"
      caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
      caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "cellular"
      caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) -> "ethernet"
      caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN) -> "vpn"
      else -> "none"
    }
    o.put("type", type)
    if (caps != null) o.put("metered", !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED))
    try {
      if (type == "wifi") {
        val info = (context.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager).connectionInfo
        val ssid = info?.ssid?.trim('"')
        if (!ssid.isNullOrEmpty() && ssid != "<unknown ssid>" && has(context, FINE)) o.put("ssid", ssid)
        if (info != null && info.rssi > -127) {
          o.put("rssi_dbm", info.rssi)
          o.put("signal", WifiManager.calculateSignalLevel(info.rssi, 5))
        }
      } else if (type == "cellular" && Build.VERSION.SDK_INT >= 28) {
        val tm = context.getSystemService(Context.TELEPHONY_SERVICE) as TelephonyManager
        tm.signalStrength?.let { o.put("signal", it.level) }
      }
    } catch (_: Exception) {
    }
    return o
  }

  private fun bluetooth(context: Context): JSONArray {
    val out = JSONArray()
    try {
      val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
      val kinds = buildSet {
        add(AudioDeviceInfo.TYPE_BLUETOOTH_A2DP)
        add(AudioDeviceInfo.TYPE_BLUETOOTH_SCO)
        add(AudioDeviceInfo.TYPE_HEARING_AID)
        if (Build.VERSION.SDK_INT >= 31) {
          add(AudioDeviceInfo.TYPE_BLE_HEADSET)
          add(AudioDeviceInfo.TYPE_BLE_SPEAKER)
          add(AudioDeviceInfo.TYPE_BLE_BROADCAST)
        }
      }
      val seen = HashSet<String>()
      for (d in audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) {
        if (d.type !in kinds) continue
        val label = d.productName?.toString()?.take(60).orEmpty()
        if (label.isEmpty() || !seen.add(label)) continue
        val lower = label.lowercase()
        val kind = when {
          Regex("\\b(car|auto|carplay)\\b").containsMatchIn(lower) -> "car"
          (Build.VERSION.SDK_INT >= 31 && d.type == AudioDeviceInfo.TYPE_BLE_SPEAKER) || Regex("speaker|boom|soundbar|jbl|home|echo").containsMatchIn(lower) -> "speaker"
          else -> "headphones"
        }
        out.put(JSONObject().put("name", label).put("kind", kind))
      }
    } catch (_: Exception) {
    }
    return out
  }

  private fun dnd(context: Context): String = try {
    when ((context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).currentInterruptionFilter) {
      NotificationManager.INTERRUPTION_FILTER_PRIORITY -> "priority"
      NotificationManager.INTERRUPTION_FILTER_ALARMS -> "alarms"
      NotificationManager.INTERRUPTION_FILTER_NONE -> "none"
      else -> "off"
    }
  } catch (_: Exception) {
    "off"
  }

  private fun appVersion(context: Context): String = try {
    context.packageManager.getPackageInfo(context.packageName, 0).versionName ?: ""
  } catch (_: Exception) {
    ""
  }

  private fun deviceName(context: Context): String = try {
    Settings.Global.getString(context.contentResolver, "device_name")?.takeIf { it.isNotBlank() } ?: Build.MODEL
  } catch (_: Exception) {
    Build.MODEL
  }

  /** What the phone is now, in the shape the hub's phone_status reads. */
  suspend fun report(context: Context, kinds: Int): JSONObject {
    val now = ZonedDateTime.now()
    val o = JSONObject()
    o.put("device", deviceName(context))
    o.put("device_info", JSONObject().put("model", Build.MODEL).put("android", Build.VERSION.RELEASE).put("app", appVersion(context)))
    o.put("ts", System.currentTimeMillis() / 1000.0)
    battery(context)?.let { o.put("battery", it) }
    o.put("time", JSONObject().put("local", now.format(DateTimeFormatter.ofPattern("HH:mm"))).put("tz", now.zone.id))
    o.put("network", network(context))
    o.put("screen_on", (context.getSystemService(Context.POWER_SERVICE) as PowerManager).isInteractive)
    try {
      val fs = StatFs(Environment.getDataDirectory().path)
      o.put("storage", JSONObject().put("free_mb", fs.availableBytes / 1_048_576).put("total_mb", fs.totalBytes / 1_048_576))
    } catch (_: Exception) {
    }
    try {
      val info = ActivityManager.MemoryInfo()
      (context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager).getMemoryInfo(info)
      o.put("memory", JSONObject().put("free_mb", info.availMem / 1_048_576).put("total_mb", info.totalMem / 1_048_576).put("low", info.lowMemory))
    } catch (_: Exception) {
    }
    o.put("dnd", dnd(context))
    o.put("bluetooth", bluetooth(context))
    val loc = try {
      fix(context)
    } catch (_: Exception) {
      null
    }
    if (loc != null) {
      val l = JSONObject().put("lat", loc.latitude).put("lon", loc.longitude).put("ts", loc.time / 1000.0)
      if (loc.hasAccuracy()) l.put("accuracy_m", loc.accuracy.toDouble())
      if (loc.hasAltitude()) l.put("altitude_m", loc.altitude)
      if (loc.hasSpeed()) l.put("speed_mps", loc.speed.toDouble())
      place(context, loc)?.let { l.put("place", it) }
      o.put("location", l)
    }
    val p = Hub.prefs(context)
    o.put(
      "app",
      JSONObject()
        .put("version", appVersion(context))
        .put("last_health_sync", p.getLong("last_sync", 0L).takeIf { it > 0 }?.let { it / 1000.0 } ?: JSONObject.NULL)
        .put("health_kinds", kinds)
        .put("location", locationState(context)),
    )
    return o
  }

  /** Reads the phone and sends it to the hub. Returns what was sent, or null when the hub could not be reached. */
  suspend fun send(context: Context, kinds: Int): JSONObject? = try {
    val body = report(context, kinds)
    Hub.post(context, "/v1/phone/report", body)
    Hub.prefs(context).edit().putLong("phone_sent", System.currentTimeMillis()).apply()
    body
  } catch (_: Exception) {
    null
  }
}
