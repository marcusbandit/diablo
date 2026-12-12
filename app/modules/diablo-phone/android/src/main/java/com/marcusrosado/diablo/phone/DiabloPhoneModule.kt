package com.marcusrosado.diablo.phone

import android.app.Activity
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.functions.Coroutine
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import kotlinx.coroutines.CancellableContinuation
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import org.json.JSONObject
import kotlin.coroutines.resume

/** The app's side of trips, phone commands and the hook audit. */
class DiabloPhoneModule : Module() {
  private val context: Context
    get() = appContext.reactContext ?: throw Exceptions.ReactContextLost()

  private var saving: CancellableContinuation<Uri?>? = null

  override fun definition() = ModuleDefinition {
    Name("DiabloPhone")

    Events("onAuditProgress")

    Function("configure") { hubs: List<String>, token: String? ->
      PhoneLink.save(context, hubs, token)
      PhoneLink.start(context)
    }

    Function("tripStatus") {
      val p = PhoneLink.prefs(context)
      mapOf(
        "access" to TripListener.allowed(context),
        "trip" to Trips.now()?.toString(),
        "lastSent" to p.getLong("trip_sent", 0L).takeIf { it > 0 }?.let { it / 1000.0 },
        "lastError" to p.getString("trip_error", null),
        "linked" to PhoneLink.connected,
      )
    }

    Function("callStatus") {
      mapOf("contacts" to Calls.allowedContacts(context), "calls" to Calls.allowedCalls(context))
    }

    Function("usageStatus") {
      mapOf("access" to Front.allowed(context))
    }

    Function("openUsageAccess") {
      open(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS, Uri.parse("package:${context.packageName}"))) ||
        open(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS))
    }

    Function("openTripAccess") {
      val mine = ComponentName(context, TripListener::class.java)
      val detail = if (Build.VERSION.SDK_INT >= 30) {
        Intent(Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS)
          .putExtra(Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME, mine.flattenToString())
      } else {
        null
      }
      (detail != null && open(detail)) || open(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
    }

    AsyncFunction("audit") Coroutine { ->
      withContext(Dispatchers.IO) {
        var last = -1
        HookAudit.run(context) { done, total ->
          val step = if (total == 0) 100 else done * 100 / total
          if (step != last) {
            last = step
            sendEvent("onAuditProgress", mapOf("done" to done, "total" to total))
          }
        }.toString()
      }
    }

    AsyncFunction("lastAudit") Coroutine { ->
      withContext(Dispatchers.IO) {
        HookAudit.file(context).takeIf { it.exists() }?.readText()
      }
    }

    AsyncFunction("uploadAudit") Coroutine { ->
      withContext(Dispatchers.IO) {
        val f = HookAudit.file(context)
        if (!f.exists()) throw AuditMissing()
        val answer = try {
          JSONObject(PhoneLink.request(context, "POST", "/v1/phone/hooks", f.readText(), gzip = true, readMs = 60_000))
        } catch (e: Exception) {
          throw UploadFailed(e.message ?: "the hub did not answer")
        }
        mapOf("apps" to answer.optInt("apps", 0))
      }
    }

    AsyncFunction("appIcon") Coroutine { pkg: String ->
      withContext(Dispatchers.IO) {
        AppIcons.file(context, pkg)?.let { Uri.fromFile(it).toString() }
      }
    }

    Function("shareAudit") {
      val f = HookAudit.file(context)
      if (!f.exists()) return@Function false
      val uri = FileProvider.getUriForFile(context, "${context.packageName}.diablo.phone.files", f)
      val send = Intent(Intent.ACTION_SEND)
        .setType("application/json")
        .putExtra(Intent.EXTRA_STREAM, uri)
        .putExtra(Intent.EXTRA_SUBJECT, "hooks.json")
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
      open(Intent.createChooser(send, null).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
    }

    AsyncFunction("saveAudit") Coroutine { name: String ->
      val f = HookAudit.file(context)
      if (!f.exists()) throw AuditMissing()
      val pick = Intent(Intent.ACTION_CREATE_DOCUMENT)
        .addCategory(Intent.CATEGORY_OPENABLE)
        .setType("application/json")
        .putExtra(Intent.EXTRA_TITLE, name)
      val uri = withContext(Dispatchers.Main) {
        val activity = appContext.currentActivity ?: throw Exceptions.MissingActivity()
        saving?.cancel()
        suspendCancellableCoroutine<Uri?> { cont ->
          saving = cont
          activity.startActivityForResult(pick, SAVE)
        }
      }
      if (uri == null) {
        false
      } else {
        withContext(Dispatchers.IO) {
          context.contentResolver.openOutputStream(uri, "wt")?.use { out -> f.inputStream().use { it.copyTo(out) } }
        }
        true
      }
    }

    OnActivityResult { _, payload ->
      if (payload.requestCode == SAVE) {
        val uri = if (payload.resultCode == Activity.RESULT_OK) payload.data?.data else null
        saving?.let { if (it.isActive) it.resume(uri) }
        saving = null
      }
    }
  }

  private fun open(intent: Intent): Boolean = try {
    val activity = appContext.currentActivity
    if (activity != null) activity.startActivity(intent) else context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    true
  } catch (_: Exception) {
    false
  }

  private class AuditMissing : CodedException("No audit yet")

  private class UploadFailed(why: String) : CodedException(why)

  private companion object {
    const val SAVE = 4311
  }
}
