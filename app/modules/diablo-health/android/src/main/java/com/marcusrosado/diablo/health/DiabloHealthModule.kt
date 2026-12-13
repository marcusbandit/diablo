package com.marcusrosado.diablo.health

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.PermissionController
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.functions.Coroutine
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import kotlinx.coroutines.CancellableContinuation
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlin.coroutines.resume

/** Health Connect and the phone's own status for the app: where they stand, asking for access, and what is sent. */
class DiabloHealthModule : Module() {
  private val context: Context
    get() = appContext.reactContext ?: throw Exceptions.ReactContextLost()

  private var waiting: CancellableContinuation<Unit>? = null

  override fun definition() = ModuleDefinition {
    Name("DiabloHealth")

    Function("configure") { hubs: List<String>, token: String? ->
      Hub.save(context, hubs, token)
      Health.schedule(context)
    }

    AsyncFunction("status") Coroutine { ->
      Health.status(context) + mapOf("location" to Phone.locationState(context))
    }

    AsyncFunction("wanted") Coroutine { ->
      Health.wanted(context).toList()
    }

    AsyncFunction("wantedForMeals") Coroutine { ->
      Health.wantedForMeals(context).toList()
    }

    // Opens Health Connect's own page for the permissions and answers once it closes.
    AsyncFunction("request") Coroutine { meals: Boolean ->
      if (Health.sdk(context) == "available") {
        val wanted = if (meals) Health.wantedForMeals(context) else Health.wanted(context)
        val intent = PermissionController.createRequestPermissionResultContract(Health.PROVIDER).createIntent(context, wanted)
        withContext(Dispatchers.Main) {
          val activity = appContext.currentActivity ?: throw Exceptions.MissingActivity()
          waiting?.cancel()
          suspendCancellableCoroutine { cont ->
            waiting = cont
            activity.startActivityForResult(intent, REQUEST)
          }
        }
      }
      Health.status(context)
    }

    OnActivityResult { _, payload ->
      if (payload.requestCode == REQUEST) {
        waiting?.let { if (it.isActive) it.resume(Unit) }
        waiting = null
      }
    }

    AsyncFunction("sync") Coroutine { ->
      Health.sync(context)
    }

    AsyncFunction("syncMeals") Coroutine { ->
      Health.syncMeals(context)
    }

    AsyncFunction("reportPhone") Coroutine { ->
      val kinds = Health.status(context)["kinds"] as? List<*>
      Phone.send(context, kinds?.size ?: 0)?.toString()
    }

    Function("openAppSettings") {
      open(
        Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}")),
      )
    }

    Function("openSettings") {
      val intent = try {
        HealthConnectClient.getHealthConnectManageDataIntent(context, Health.PROVIDER)
      } catch (_: Exception) {
        Intent("android.health.connect.action.HEALTH_HOME_SETTINGS")
      }
      open(intent)
    }

    // Google Health by its package, or its page in Play when it is not on the phone.
    Function("openGoogleHealth") {
      val launch = context.packageManager.getLaunchIntentForPackage(GOOGLE_HEALTH)
      (launch != null && open(launch)) || open(Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=$GOOGLE_HEALTH")))
    }

    Function("openStore") {
      open(
        Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=${Health.PROVIDER}&url=healthconnect%3A%2F%2Fonboarding"))
          .setPackage("com.android.vending"),
      ) || open(Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=${Health.PROVIDER}")))
    }
  }

  private fun open(intent: Intent): Boolean = try {
    val activity = appContext.currentActivity
    if (activity != null) activity.startActivity(intent) else context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    true
  } catch (_: Exception) {
    false
  }

  private companion object {
    const val REQUEST = 4207
    const val GOOGLE_HEALTH = "com.fitbit.FitbitMobile"
  }
}
