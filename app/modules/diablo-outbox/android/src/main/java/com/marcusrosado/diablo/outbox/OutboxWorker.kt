package com.marcusrosado.diablo.outbox

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.facebook.react.ReactApplication
import com.facebook.react.ReactInstanceEventListener
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.ReactContext
import com.facebook.react.bridge.UiThreadUtil
import com.facebook.react.jstasks.HeadlessJsTaskConfig
import com.facebook.react.jstasks.HeadlessJsTaskContext
import com.facebook.react.jstasks.HeadlessJsTaskEventListener
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Sends the messages that wait while the app is closed. The queue and the sending are the app's own
 * (src/engine): this only starts its JavaScript, with no screen, once the phone has a connection.
 */
class OutboxWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
  override suspend fun doWork(): Result {
    val done = CompletableDeferred<Boolean>()
    waiting = done
    val sent = withTimeoutOrNull(LIMIT_MS) {
      withContext(Dispatchers.Main) { start(done) }
      done.await()
    }
    return if (sent == true) Result.success() else Result.retry()
  }

  private fun start(done: CompletableDeferred<Boolean>) {
    val host = (applicationContext as? ReactApplication)?.reactHost
    if (host == null) {
      done.complete(false)
      return
    }
    val ready = host.currentReactContext
    if (ready != null) {
      run(ready, done)
      return
    }
    host.addReactInstanceEventListener(object : ReactInstanceEventListener {
      override fun onReactContextInitialized(context: ReactContext) {
        host.removeReactInstanceEventListener(this)
        run(context, done)
      }
    })
    host.start()
  }

  private fun run(context: ReactContext, done: CompletableDeferred<Boolean>) {
    val tasks = HeadlessJsTaskContext.getInstance(context)
    var id = 0
    // A task that ended without a word, a crash in the JavaScript say, goes again later.
    val listener = object : HeadlessJsTaskEventListener {
      override fun onHeadlessJsTaskStart(taskId: Int) = Unit

      override fun onHeadlessJsTaskFinish(taskId: Int) {
        if (taskId != id) return
        tasks.removeTaskEventListener(this)
        done.complete(false)
      }
    }
    UiThreadUtil.runOnUiThread {
      tasks.addTaskEventListener(listener)
      id = tasks.startTask(HeadlessJsTaskConfig(TASK, Arguments.createMap(), LIMIT_MS, true))
    }
  }

  companion object {
    private const val TASK = "DiabloOutbox"
    private const val LIMIT_MS = 9 * 60_000L

    @Volatile private var waiting: CompletableDeferred<Boolean>? = null

    /** The open app sends by itself, so this only starts if the line is still there a little later. */
    fun schedule(context: Context) {
      val request = OneTimeWorkRequestBuilder<OutboxWorker>()
        .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
        .setInitialDelay(15, TimeUnit.SECONDS)
        .setBackoffCriteria(BackoffPolicy.LINEAR, 30, TimeUnit.SECONDS)
        .build()
      WorkManager.getInstance(context).enqueueUniqueWork(TASK, ExistingWorkPolicy.REPLACE, request)
    }

    fun cancel(context: Context) {
      WorkManager.getInstance(context).cancelUniqueWork(TASK)
    }

    fun finish(all: Boolean) {
      waiting?.complete(all)
    }
  }
}
