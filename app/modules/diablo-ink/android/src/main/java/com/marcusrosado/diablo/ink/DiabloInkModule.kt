package com.marcusrosado.diablo.ink

import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class DiabloInkModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("DiabloInk")

    Function("drawn") {
      val activity = appContext.currentActivity ?: return@Function false
      activity.runOnUiThread { runCatching { activity.reportFullyDrawn() } }
      true
    }

    View(InkView::class) {
      Prop("live") { view: InkView, live: Boolean -> view.live = live }
      Prop("still") { view: InkView, still: Boolean -> view.still = still }
    }
  }
}
