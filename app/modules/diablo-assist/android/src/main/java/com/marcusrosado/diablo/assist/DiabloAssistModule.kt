package com.marcusrosado.diablo.assist

import android.Manifest
import android.app.role.RoleManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import android.view.WindowManager
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.Promise
import expo.modules.kotlin.functions.Queues
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/** The app's side of the assistant: hand it the hub, and see and open what it needs. */
class DiabloAssistModule : Module() {
  private val context: Context
    get() = appContext.reactContext ?: throw Exceptions.ReactContextLost()

  private val onTalk: (Talk.Now) -> Unit = { sendEvent("onTalk", talkMap(it)) }

  private val onDictated: (String, String?, Timed?) -> Unit = { text, why, timed ->
    sendEvent("onDictated", mapOf("text" to text, "why" to why, "by" to timed?.by, "ended" to timed?.endedAt?.toDouble(), "wordsMs" to timed?.wordsMs?.toDouble()))
  }

  private val onAloud: (Aloud.Phase) -> Unit = { sendEvent("onAloud", mapOf("phase" to it.name.lowercase())) }

  private val onAloudTick: () -> Unit = { sendEvent("onAloudTick") }

  private fun talkMap(n: Talk.Now) = mapOf(
    "phase" to n.phase.name.lowercase(),
    "heard" to n.heard,
    "reply" to n.reply,
    "asks" to n.asks,
    "queued" to n.queued,
    "dictating" to n.dictating,
  )

  override fun definition() = ModuleDefinition {
    Name("DiabloAssist")

    Events("onTalk", "onDictated", "onAloud", "onAloudTick")

    OnStartObserving {
      Talk.listen(onTalk)
      Talk.dictated = onDictated
      Aloud.listen(onAloud)
      Aloud.tick = onAloudTick
    }

    OnStopObserving {
      Talk.unlisten(onTalk)
      if (Talk.dictated === onDictated) Talk.dictated = null
      Aloud.unlisten(onAloud)
      if (Aloud.tick === onAloudTick) Aloud.tick = null
    }

    OnDestroy {
      Talk.unlisten(onTalk)
      if (Talk.dictated === onDictated) Talk.dictated = null
      Aloud.unlisten(onAloud)
      if (Aloud.tick === onAloudTick) Aloud.tick = null
    }

    Function("screenKeepOn") { on: Boolean ->
      val activity = appContext.currentActivity
      if (activity != null) {
        activity.runOnUiThread {
          if (on) activity.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
          else activity.window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
      }
    }

    // Where his voice comes out: the loudspeaker (on, the default) or the earpiece. Kept on the device.
    Function("routeSpeaker") { Route.speaker(context) }

    Function("routeSetSpeaker") { on: Boolean ->
      Route.setSpeaker(context, on)
    }

    // Replies to the app's own lines, read aloud while that switch is on.
    AsyncFunction("aloudWaiting") { on: Boolean -> Aloud.waiting(context, on) }.runOnQueue(Queues.MAIN)

    AsyncFunction("aloudSay") { id: Double, text: String, persona: String?, asked: Double ->
      Aloud.say(context, Aloud.Reply(id.toLong(), text, persona, (asked * 1000).toLong()))
    }.runOnQueue(Queues.MAIN)

    AsyncFunction("aloudReplay") { text: String, persona: String?, promise: Promise ->
      Aloud.replay(context, Aloud.Reply(0, text, persona, System.currentTimeMillis(), over = { promise.resolve(it.name.lowercase()) }))
    }.runOnQueue(Queues.MAIN)

    AsyncFunction("aloudClip") { path: String, promise: Promise ->
      Aloud.replay(context, Aloud.Reply(0, path, null, System.currentTimeMillis(), over = { promise.resolve(it.name.lowercase()) }, clip = path))
    }.runOnQueue(Queues.MAIN)

    AsyncFunction("aloudStop") { Aloud.stop(context) }.runOnQueue(Queues.MAIN)

    AsyncFunction("aloudOff") { Aloud.off(context) }.runOnQueue(Queues.MAIN)

    Function("aloudNow") { Aloud.phase.name.lowercase() }

    // Voice in the app itself: the same conversation the assistant holds, shown full screen.
    Function("talkNow") { talkMap(Talk.now) }

    // Talk is main thread code (the recognizer, the player, its turn): every call that changes it
    // runs there, never on the JS thread.
    AsyncFunction("talkHear") {
      // A reply that asks is heard again by the voice page itself, not by a session or the ears
      // that held the line before.
      Talk.again = null
      Talk.begin()
      Talk.hear(context)
    }.runOnQueue(Queues.MAIN)

    // The composer's mic: one line heard, its words back to the field, nothing sent. On the practice page the
    // question it answers goes along, and the language the hub expects.
    AsyncFunction("talkDictate") { patient: Boolean?, item: String?, hear: String?, waitMs: Int? ->
      Talk.dictate(context, patient == true, Question.of(item, hear), waitMs ?: Talk.PATIENT_WAIT_MS)
    }.runOnQueue(Queues.MAIN)

    AsyncFunction("talkStopDictating") { Talk.stopDictating() }.runOnQueue(Queues.MAIN)

    AsyncFunction("talkFinish") { Talk.finishHearing() }.runOnQueue(Queues.MAIN)

    AsyncFunction("talkStopSpeaking") { Talk.stopSpeaking() }.runOnQueue(Queues.MAIN)

    // Whether his replies here are said or only shown. Kept on the device, also for replies while the app is closed.
    Function("talkAloud") { Talk.talkAloud(context) }

    Function("talkSetAloud") { on: Boolean -> Talk.setTalkAloud(context, on) }

    AsyncFunction("talkQuiet") { Talk.quiet() }.runOnQueue(Queues.MAIN)

    Function("talkLevel") {
      if (Talk.now.phase == Talk.Phase.LISTENING) Talk.micLevel else Talk.voiceLevel()
    }

    Function("configure") { hubs: List<String>, token: String? ->
      HubLink.save(context, hubs, token)
      Talk.resume(context)
    }

    Function("status") {
      val roles = context.getSystemService(RoleManager::class.java)
      mapOf(
        "assistant" to (roles?.isRoleHeld(RoleManager.ROLE_ASSISTANT) == true),
        "overlay" to Settings.canDrawOverlays(context),
        "mic" to (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED),
        "wake" to WakeService.enabled(context),
        "wakeChosen" to WakeService.chosen(context),
        "hearing" to WakeService.status.name.lowercase(),
      )
    }

    // His ears for "Diablo" and "Milim" with the screen off. On starts them now, while the app is in front.
    Function("setWake") { on: Boolean ->
      WakeService.setEnabled(context, on)
      if (on) WakeService.start(context) else WakeService.stop(context)
    }

    // The page he is on in the app, so a line he speaks there is answered there. Null when he leaves it.
    Function("setWhere") { section: String?, parts: List<String> ->
      HubLink.where(section, parts)
    }

    // Called as the app opens: ears that Android would not start in the background start here.
    Function("resumeWake") {
      WakeService.start(context)
    }

    // The assistant role cannot be asked for with a dialog: Android keeps it in its own settings page.
    Function("openAssistantSettings") {
      open(Intent(Settings.ACTION_VOICE_INPUT_SETTINGS), Intent(Settings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS))
    }

    Function("openOverlaySettings") {
      open(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + context.packageName)))
    }
  }

  private fun open(vararg intents: Intent) {
    val starter = appContext.currentActivity ?: context
    for (intent in intents) {
      if (starter === context) intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
      try {
        starter.startActivity(intent)
        return
      } catch (_: Exception) {
        // This phone has no such page: try the next.
      }
    }
  }
}
