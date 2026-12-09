package com.marcusrosado.diablo.health

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters

/**
 * While the app is closed: the phone's status and location every run, and Health Connect when it is
 * due. Nothing granted means nothing to send.
 */
class HealthWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
  override suspend fun doWork(): Result {
    val context = applicationContext
    try {
      Health.sync(context, 240_000)
    } catch (_: Exception) {
    }
    try {
      val kinds = if (Health.sdk(context) == "available") Health.status(context)["kinds"] as? List<*> else null
      Phone.send(context, kinds?.size ?: 0)
    } catch (_: Exception) {
    }
    return Result.success()
  }
}
