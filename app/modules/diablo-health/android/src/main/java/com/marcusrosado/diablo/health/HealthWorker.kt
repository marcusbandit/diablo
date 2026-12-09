package com.marcusrosado.diablo.health

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters

/** Sends today's totals to the hub while the app is closed. Nothing granted means nothing to send. */
class HealthWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
  override suspend fun doWork(): Result {
    return try {
      Health.sync(applicationContext)
      Result.success()
    } catch (_: Exception) {
      Result.success()
    }
  }
}
