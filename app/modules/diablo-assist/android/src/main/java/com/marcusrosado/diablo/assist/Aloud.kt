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
      made?.voice?.stop()
      over?.invoke(how)
      over = null
    }

    internal fun handOn(next: Reply, how: Heard) {
      val mine = over ?: return
      over = null
      next.over = { mine(how) }
    }
  }

  /** What is said for a reply, its first sound here or on its way. state: every word of it, a sum-up or its first part. */
  internal class Made(val words: String, val state: String, val pieces: List<Lines.Piece>, val clip: Sound? = null) {
    var voice: Voice? = null
  }

  private const val TAG = "DiabloAloud"

  private const val TICK_MS = 5_000L
  private const val WAIT_MS = 20 * 60_000L
  private const val KEPT = 50

  private val main = Handler(Looper.getMainLooper())
  private val voice = Executors.newCachedThreadPool()
  private val speaker = Speaker(AudioAttributes.USAGE_MEDIA, routed = false)
  private val clips = Clips<Sound>()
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
      speaker.stop()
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
    if (reply.making) return
    reply.made?.let { return begin(app, reply, it) }
    reply.making = true
    voice.execute {
      val made = try {
        make(app, reply)
      } catch (e: Exception) {
        Log.w(TAG, "a reply could not be said: ${e.message}")
        null
      }
      main.post {
        if (made == null) return@post failed(app, reply)
        reply.made = made
        if (current !== reply && reply !in queue) return@post
        made.voice = voice(app, reply, made).apply {
          made.pieces.forEach(::add)
          end()
        }
      }
    }
  }

  private fun failed(app: Context, reply: Reply) {
    reply.making = false
    reply.made = null
    if (current !== reply) return
    // The low note says the reply is there to read. A recording has nothing to read, so it fails quietly.
    if (reply.clip == null && Spoken.words(reply.text).isNotEmpty()) {
      if (!talking() && !calling(app)) Chime.play(Chime.Sound.NEVER)
      tell(app, reply, "none")
    }
    ended(app, Heard.FAILED)
  }

  private fun voice(app: Context, reply: Reply, made: Made): Voice {
    var begun = false
    return Voice(speaker, app, object : Voice.Events {
      override fun ready() {
        reply.making = false
        if (current === reply) begin(app, reply, made)
      }

      override fun mute() = failed(app, reply)

      override fun started() {
        begun = true
        hold(app)
        show(app)
      }

      override fun lost() {
        if (current === reply) stop(app)
      }

      override fun done(whole: Boolean) {
        if (current !== reply) return
        val all = whole && made.voice?.torn != true
        tell(app, reply, if (all) made.state else if (begun) "part" else "none", if (all) made.words else "")
        ended(app, if (all) Heard.PLAYED else if (begun) Heard.STOPPED else Heard.FAILED)
      }
    }, atOnce = false) { piece, grip -> made.clip ?: sound(app, reply, piece, grip) }
  }

  /** What to say for a reply, or null when it has no words to say. Blocks while a long one is summed up. */
  private fun make(app: Context, reply: Reply): Made? {
    reply.clip?.let { path ->
      val sound = Sound.of(HubLink.getBytes(app, path, readMs = 15_000)) ?: return null
      return Made("", "all", listOf(Lines.Piece(path)), sound)
    }
    val words = Spoken.words(reply.text)
    if (words.isEmpty()) return null
    if (reply.again || Spoken.readWhole(words)) return Made(words, "all", pieces(words, reply))
    val sum = try {
      HubLink.sumUp(HubLink.wire(app), reply.text, reply.persona)
    } catch (_: Exception) {
      ""
    }
    if (sum.isNotEmpty()) return Made("", "short", listOf(Lines.Piece(sum)))
    val first = Spoken.upTo(words, Spoken.LONG)
    return Made(first, "part", pieces(first, reply))
  }

  private fun pieces(words: String, reply: Reply): List<Lines.Piece> {
    val message = reply.id.takeIf { it > 0 } ?: return listOf(Lines.Piece(words))
    return Spoken.pieces(words).map { Lines.Piece(it, message = message) }
  }

  /** Starts to fetch a line. One that belongs to no reply, as in practice, is kept for the next time it is asked for. */
  private fun sound(app: Context, reply: Reply, piece: Lines.Piece, grip: Wire.Grip): Sound {
    if (reply.id > 0) return Sound(piece.text).also { fetch(app, reply, piece, it, grip) }
    return clips.of(reply.persona, piece.text) { Sound(piece.text).also { fetch(app, reply, piece, it, null) } }
  }

  private fun fetch(app: Context, reply: Reply, piece: Lines.Piece, sound: Sound, grip: Wire.Grip?) = voice.execute {
    try {
      HubLink.speech(HubLink.wire(app), piece, reply.persona, sound, grip = grip, patienceMs = if (grip != null) HubLink.SAY_PATIENCE_MS else 0)
    } catch (e: Exception) {
      if (grip?.gone != true) Log.w(TAG, "a reply could not be said: ${e.message}")
      sound.finish(false)
    }
    if (grip == null && sound.broken) clips.forget(reply.persona, piece.text, sound)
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
    made.voice?.play()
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
    if (!speaker.playing) {
      if (again && !reply.again) return
      current = null
      show(app)
      return reply.ended(Heard.STOPPED)
    }
    val made = reply.made
    val heard = Spoken.heard(made?.words.orEmpty(), made?.voice?.share ?: 0f)
    speaker.stop()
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
        HubLink.played(HubLink.wire(app), reply.id, state, said)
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
      current != null && speaker.playing && session != null -> Phase.SPEAKING
      waiting || current != null || queue.isNotEmpty() -> Phase.WAITING
      else -> Phase.IDLE
    }
    if (next == phase) return
    phase = next
    if (next == Phase.IDLE) AloudService.stop() else app?.let { AloudService.show(it) }
    listeners.toList().forEach { it(next) }
  }
}
