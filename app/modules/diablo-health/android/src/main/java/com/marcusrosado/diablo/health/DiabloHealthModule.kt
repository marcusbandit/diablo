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

/** Health Connect for the app: where it stands, asking for access, and today's numbers. */
class DiabloHealthModule : Module() {
  private val context: Context
    get() = appContext.reactContext ?: throw Exceptions.ReactContextLost()

  private var waiting: CancellableContinuation<Unit>? = null

  override fun definition() = ModuleDefinition {
    Name("DiabloHealth")

    Function("configure") { hubs: List<String>, token: String? ->
      Health.save(context, hubs, token)
      Health.schedule(context)
    }

    AsyncFunction("status") Coroutine { ->
      Health.status(context)
    }

    // Opens Health Connect's own page for the permissions and answers once it closes.
    AsyncFunction("request") Coroutine { ->
      if (Health.sdk(context) == "available") {
        val wanted = Health.wanted(context)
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

    Function("openSettings") {
      val intent = try {
        HealthConnectClient.getHealthConnectManageDataIntent(context, Health.PROVIDER)
      } catch (_: Exception) {
        Intent("android.health.connect.action.HEALTH_HOME_SETTINGS")
      }
      open(intent)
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
  }
}
