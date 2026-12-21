package com.marcusrosado.diablo.assist

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.session.MediaSession
import android.media.session.PlaybackState
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.io.File
import java.util.concurrent.Executors

/**
 * Reads his replies to the app's own lines aloud while that switch is on, in the voice Talk uses,
 * through whatever plays the phone's media: headphones when they are on. Talk speaks its own replies,
 * so it never hands one here, and while Talk hears, thinks or speaks a reply waits its turn.
 *
 * The app says when a line is on its way (waiting) and hands over the reply it got back (say). Between
 * the two AloudService keeps the phone awake enough for that to work with the screen off. Nothing here
 * can hold up the text: it is on screen before a word is said. Every function runs on the main thread.
 */
object Aloud {
  enum class Phase { IDLE, WAITING, SPEAKING }

  enum class Heard { PLAYED, STOPPED, FAILED }

  /** id is the reply's message on the hub, 0 when it has none. asked is when its line was sent, in ms. clip is a hub path whose wav is
   * played in place of the words, such as a practice recording. */
  class Reply(val id: Long, val text: String, val persona: String?, val asked: Long, private var over: ((Heard) -> Unit)? = null, val clip: String? = null) {
    internal var made: Made? = null
    internal var making = false
    internal val again = over != null

    internal fun ended(how: Heard) {
      over?.invoke(how)
      over = null
    }

    internal fun handOn(next: Reply, how: Heard) {
      val mine = over ?: return
      over = null
      next.over = { mine(how) }
    }
  }

  /** What is said for a reply, as a clip. whole: every word of it, not a sum-up or its first part. */
  internal class Made(val wav: ByteArray, val words: String, val state: String)

  private const val TAG = "DiabloAloud"

  private const val TICK_MS = 5_000L
  private const val WAIT_MS = 20 * 60_000L
  private const val KEPT = 50

  private val main = Handler(Looper.getMainLooper())
  private val voice = Executors.newCachedThreadPool()
  private val player = Player(AudioAttributes.USAGE_MEDIA, routed = false)
  private val clips = Clips()
  private val listeners = LinkedHashSet<(Phase) -> Unit>()
  private val queue = ArrayDeque<Reply>()
  private val taken = LinkedHashSet<Long>()

  private var current: Reply? = null
  private var waiting = false
  /** Replies to lines sent before this stay silent: he stopped them before they came. */
  private var silentTo = 0L
  private var talkWatched = false
  private var session: MediaSession? = null
  private var unplugged: BroadcastReceiver? = null

  @Volatile var phase = Phase.IDLE
    private set

  val speaking get() = phase == Phase.SPEAKING

  /** Called every few seconds while a line is on its way: the app's own timers stand still behind a dark screen. */
  var tick: (() -> Unit)? = null

  fun listen(fn: (Phase) -> Unit) {
    listeners.add(fn)
    fn(phase)
  }

  fun unlisten(fn: (Phase) -> Unit) {
    listeners.remove(fn)
  }

  private val beat = object : Runnable {
    override fun run() {
      if (!waiting) return
      tick?.invoke()
      main.postDelayed(this, TICK_MS)
    }
  }

  private val giveUp = Runnable {
    waiting = false
    show(null)
  }

  /** A line is on its way and its reply will be read, or no line is any more. */
  fun waiting(context: Context, on: Boolean) {
    val app = context.applicationContext
    main.removeCallbacks(giveUp)
    main.removeCallbacks(beat)
    waiting = on
    if (on) {
      main.postDelayed(giveUp, WAIT_MS)
      main.postDelayed(beat, TICK_MS)
    }
    val before = phase
    show(app)
    // Another line on its way starts the time awake over, and a service refused before gets its chance.
    if (on && phase == before) AloudService.show(app)
  }

  /** Reads a reply, after any before it. The same reply handed over twice is read once. */
  fun say(context: Context, reply: Reply) {
    if (reply.asked <= silentTo || reply.id > 0 && !taken.add(reply.id)) return
    while (taken.size > KEPT) taken.remove(taken.first())
    val app = context.applicationContext
    watchTalk(app)
    queue.addLast(reply)
    if (reply.id <= 0) {
      drop { it.again }
      if (current?.again == true) cut(app, again = false)
    }
    show(app)
    next(app)
  }

  private fun drop(which: (Reply) -> Boolean) = queue.filter(which).forEach {
    queue.remove(it)
    it.ended(Heard.STOPPED)
  }

  fun replay(context: Context, reply: Reply) {
    val app = context.applicationContext
    watchTalk(app)
    drop { it.again || holds(it, reply) }
    queue.addFirst(reply)
    current?.let { now ->
      if (phase == Phase.SPEAKING) return@let cut(app, again = false)
      player.stop()
      release(app)
      current = null
      if (now.again || holds(now, reply)) now.ended(Heard.STOPPED) else queue.add(1, now)
    }
    show(app)
    next(app)
  }

  private fun holds(line: Reply, asked: Reply) = line.id <= 0 && line.persona == asked.persona && Spoken.words(asked.text) == Spoken.words(line.text)

  private fun watchTalk(app: Context) {
    if (talkWatched) return
    talkWatched = true
    Talk.listen { if (talking()) cut(app) else next(app) }
  }

  /** Stops the reading part way, with what waits behind it. With nothing read yet, the reply on its way stays silent. */
  fun stop(context: Context) {
    val app = context.applicationContext
    if (current == null && queue.isEmpty()) {
      silentTo = System.currentTimeMillis()
      waiting = false
    }
    val dropped = queue.toList()
    queue.clear()
    cut(app, again = false)
    dropped.forEach { it.ended(Heard.STOPPED) }
    show(app)
  }

  /** The switch went off: nothing more is read. */
  fun off(context: Context) {
    stop(context)
    silentTo = System.currentTimeMillis()
    waiting = false
    show(context.applicationContext)
  }

  private fun talking() = Talk.busy || Talk.now.phase == Talk.Phase.LISTENING

  private fun calling(app: Context) = app.getSystemService(AudioManager::class.java)?.mode != AudioManager.MODE_NORMAL

  private fun next(app: Context) {
    if (current != null || talking()) return
    val reply = queue.removeFirstOrNull() ?: return show(app)
    current = reply
    show(app)
    reply.made?.let { return begin(app, reply, it) }
    if (reply.making) return
    reply.making = true
    voice.execute {
      val made = try {
        make(app, reply)
      } catch (e: Exception) {
        Log.w(TAG, "a reply could not be said: ${e.message}")
        null
      }
      main.post {
        reply.making = false
        reply.made = made
        if (current !== reply) return@post
        if (made != null) return@post begin(app, reply, made)
        // The low note says the reply is there to read. A recording has nothing to read, so it fails quietly.
        if (reply.clip == null && Spoken.words(reply.text).isNotEmpty()) {
          if (!talking() && !calling(app)) Chime.play(Chime.Sound.NEVER)
          tell(app, reply, "none")
        }
        ended(app, Heard.FAILED)
      }
    }
  }

  /** The clip for a reply, or null when it has no words to say. Blocks. */
  private fun make(app: Context, reply: Reply): Made? {
    reply.clip?.let { return Made(HubLink.getBytes(app, it, readMs = 15_000), "", "all") }
    val words = Spoken.words(reply.text)
    if (words.isEmpty()) return null
    if (reply.again || Spoken.readWhole(words)) return Made(clip(app, words, reply), words, "all")
    val sum = try {
      HubLink.sumUp(app, reply.text, reply.persona)
    } catch (_: Exception) {
      ""
    }
    if (sum.isNotEmpty()) return Made(HubLink.speech(app, sum, reply.persona), "", "short")
    val first = Spoken.upTo(words, Spoken.LONG)
    return Made(clip(app, first, reply), first, "part")
  }

  private fun clip(app: Context, words: String, reply: Reply): ByteArray {
    val message = reply.id.takeIf { it > 0 }
    val make = { HubLink.speech(app, words, reply.persona, message = message) }
    return if (message == null) clips.of(reply.persona, words, make) else make()
  }

  private fun begin(app: Context, reply: Reply, made: Made) {
    if (talking()) {
      // He started to speak while the clip was made: it is said once Talk is done.
      current = null
      queue.addFirst(reply)
      return show(app)
    }
    if (calling(app)) {
      // Never into a phone call.
      tell(app, reply, "none")
      return ended(app, Heard.FAILED)
    }
    val file = try {
      File(app.cacheDir, "diablo-aloud.wav").apply { writeBytes(made.wav) }
    } catch (_: Exception) {
      tell(app, reply, "none")
      return ended(app, Heard.FAILED)
    }
    var begun = false
    player.play(
      app, file,
      started = {
        begun = true
        hold(app)
        show(app)
      },
      lost = { if (current === reply) stop(app) },
      done = { whole ->
        if (current === reply) {
          tell(app, reply, if (whole) made.state else if (begun) "part" else "none", if (whole) made.words else "")
          ended(app, if (whole) Heard.PLAYED else if (begun) Heard.STOPPED else Heard.FAILED)
        }
      },
    )
  }

  private fun ended(app: Context, how: Heard) {
    val reply = current
    current = null
    release(app)
    show(app)
    val after = queue.firstOrNull()
    if (how != Heard.STOPPED && reply != null && reply.again && after != null && after.id <= 0 && !after.again) reply.handOn(after, how)
    reply?.ended(how)
    next(app)
  }

  /** Ends the reply being read. again: one still being made is read later, not dropped. */
  private fun cut(app: Context, again: Boolean = true) {
    val reply = current ?: return
    if (!player.playing) {
      if (again && !reply.again) return
      current = null
      show(app)
      return reply.ended(Heard.STOPPED)
    }
    val made = reply.made
    val heard = Spoken.heard(made?.words.orEmpty(), player.share)
    player.stop()
    tell(app, reply, if (made?.state == "short") "short" else "cut", heard)
    current = null
    release(app)
    show(app)
    reply.ended(Heard.STOPPED)
  }

  /** Tells the hub how much was really played, which is all it may call spoken. Never matters to the reply. */
  private fun tell(app: Context, reply: Reply, state: String, said: String = "") {
    if (reply.id <= 0) return
    voice.execute {
      try {
        HubLink.played(app, reply.id, state, said)
      } catch (e: Exception) {
        Log.i(TAG, "the hub did not hear what was played: ${e.message}")
      }
    }
  }

  /** While he speaks: the headphones' button stops him, and so does taking them off. */
  private fun hold(app: Context) {
    release(app)
    session = MediaSession(app, TAG).apply {
      setCallback(object : MediaSession.Callback() {
        override fun onPause() = stop(app)
        override fun onStop() = stop(app)
      }, main)
      setPlaybackState(
        PlaybackState.Builder()
          .setActions(PlaybackState.ACTION_PAUSE or PlaybackState.ACTION_STOP or PlaybackState.ACTION_PLAY_PAUSE)
          .setState(PlaybackState.STATE_PLAYING, 0, 1f)
          .build(),
      )
      isActive = true
    }
    unplugged = object : BroadcastReceiver() {
      override fun onReceive(context: Context, intent: Intent) = stop(app)
    }.also { app.registerReceiver(it, IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY)) }
  }

  private fun release(app: Context) {
    session?.release()
    session = null
    unplugged?.let { app.unregisterReceiver(it) }
    unplugged = null
  }

  private fun show(app: Context?) {
    val next = when {
      current != null && player.playing && session != null -> Phase.SPEAKING
      waiting || current != null || queue.isNotEmpty() -> Phase.WAITING
      else -> Phase.IDLE
    }
    if (next == phase) return
    phase = next
    if (next == Phase.IDLE) AloudService.stop() else app?.let { AloudService.show(it) }
    listeners.toList().forEach { it(next) }
  }
}
