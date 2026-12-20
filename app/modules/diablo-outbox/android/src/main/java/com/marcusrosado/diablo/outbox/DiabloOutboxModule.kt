package com.marcusrosado.diablo.outbox

import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class DiabloOutboxModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("DiabloOutbox")

    Function("later") { waiting: Boolean ->
      val context = appContext.reactContext?.applicationContext ?: return@Function
      if (waiting) OutboxWorker.schedule(context) else OutboxWorker.cancel(context)
    }

    Function("delivered") { all: Boolean -> OutboxWorker.finish(all) }
  }
}
