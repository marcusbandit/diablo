package com.marcusrosado.diablo.assist

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.util.Log
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import com.marcusrosado.diablo.face.HeadRig
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.OutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.sqrt
import org.json.JSONObject

/**
 * One conversation with him on the phone, shared by the assistant session and the overlay so a
 * turn keeps going when the session closes. Voice first: a session opens listening, what he
 * hears goes to the hub with the screen, and the reply is shown and spoken while it is written, in
 * his own voice, the one the hub renders for the desk, never a voice Android picks.
 */
object Talk {
  enum class Phase { RESTING, LISTENING, THINKING, SPEAKING, TROUBLE }

  /**
   * asks: the reply waits on Marcus. spoken: he said it aloud, so it was heard, not only read.
   * queued: his line waits for a hub that is down or restarting, and goes by itself once one is back.
   * dictating: what is heard goes into the app's field as text, not to him. While he speaks the reply still
   * grows, and one shown while he thinks is the part he said before he went to look at something.
   */
  data class Now(val phase: Phase, val heard: String, val reply: String, val asks: Boolean = false, val spoken: Boolean = false, val queued: Boolean = false, val dictating: Boolean = false)

  private const val HEARD_MS = 2_500L
  private const val READ_MS = 2_000L
  private const val PER_CHAR_MS = 50L
  private const val MAX_READ_MS = 10_000L
  private const val TROUBLE_MS = 4_000L

  /**
   * How long a finished reply stays on screen before he goes, or null while he still has
   * something to do or the reply waits on Marcus.
   */
  fun closeAfter(n: Now): Long? {
    if (n.reply.isEmpty()) return null
    val read = minOf(READ_MS + n.reply.length * PER_CHAR_MS, MAX_READ_MS)
    return when (n.phase) {
      Phase.RESTING -> if (n.asks) null else if (n.spoken) HEARD_MS else read
      Phase.TROUBLE -> maxOf(read, TROUBLE_MS)
      else -> null
    }
  }

  private val main = Handler(Looper.getMainLooper())
  private val work = Executors.newSingleThreadExecutor()
  private val voice = Executors.newCachedThreadPool()
  private val go: (() -> Unit) -> Unit = { voice.execute(it) }
  private val listeners = LinkedHashSet<(Now) -> Unit>()

  var now = Now(Phase.RESTING, "", "")
    private set

  /** The name he was called by, "diablo" or "milim", when a wake word opened this conversation. */
  @Volatile var persona: String? = null
    private set(value) {
      if (field == value) return
      field = value
      // One head is wider than the other, so whoever draws it makes room before the next state comes.
      main.post { listeners.toList().forEach { it(now) } }
    }

  @Volatile private var screen: ScreenRead? = null
  private var shot: Picture? = null
  /** The screen goes with the first line of a session only; later lines are about the talk. */
  @Volatile private var screenSent = false
  @Volatile private var turn = 0

  /** True while the line being heard is dictation for the app's field. */
  @Volatile var dictating = false
    private set
  /** Whether the line being heard may have long pauses in it: an answer in practice, which he thinks through aloud. */
  @Volatile private var patience = false
  @Volatile private var patientWait = PATIENT_WAIT_MS

  /** The practice question the line being heard answers, or null outside practice. */
  @Volatile private var question: Question? = null
  /** The practice question his last reply left open, and since when. */
  private var left: Question? = null
  private var leftAt = 0L

  /** Counts dictations, so one that was stopped or replaced never reports. */
  private var dictation = 0
  /**
   * Takes what dictation heard, on the main thread: the words, empty when nothing was heard, why
   * when the microphone itself failed, and for an answer in practice what heard it and when.
   */
  var dictated: ((String, String?, Timed?) -> Unit)? = null

  /** How loud Marcus is right now while he is heard, 0 to 1, for the halo. */
  @Volatile var micLevel = 0f
    private set
  /** Called once he finished saying a reply that asks something: listen for the answer. */
  var again: (() -> Unit)? = null
  /** The question he is waiting on, kept on the card while the answer is heard. */
  private var asked = ""
  /** What the one who is on feels about the line it heard or is about to say. */
  @Volatile private var felt: HeadRig.Felt? = null
  @Volatile private var finishRecording = false

  /** The phone's own recognizer, fed the clip as it is recorded, only to show his words live. */
  private var recognizer: SpeechRecognizer? = null
  /** Google's speech model on the phone, which shows them in practice where the phone has it. */
  private var model: PhoneModel? = null
  @Volatile private var feed: Feeder? = null
  private var source: ParcelFileDescriptor? = null
  /** What shows his words now, for the hub's log when they have to stand in for the hub's own. */
  @Volatile private var liveBy = ANDROID
  /** Everything recorded of this line, so a recognizer that takes over late still hears it from the start. */
  private var taken = ByteArrayOutputStream()
  private val feeding = Any()
  /** What the live recognizer has settled so far, and its guess at the piece being said. */
  private var settled = ""
  private var live = ""
  private var wordsAt = 0L
  @Volatile private var recording: Thread? = null
  @Volatile private var stopRecording = false
  private val speaker = Speaker(AudioAttributes.USAGE_ASSISTANT)

  /** One line of his and the reply to it as it comes. Main thread only. */
  private class Telling(val mine: Int, val line: HubLink.Line, val wire: Wire, val points: Points?) {
    var text = ""
    /** A sentence of the answer itself came, not only the opening one that buys time. */
    var real = false
    var over = false
    /** Marcus stopped it: it goes on in writing only. */
    var stopped = false
    /** It cannot be heard, or was not to be. */
    var silent = false
    var asks = false
    var voice: Voice? = null
    val said = HashSet<String>()
    /** What was said before the hub had to be asked for the answer again. */
    var before: Set<String> = emptySet()
    var hub: JSONObject? = null
    var told = false
  }

  private var telling: Telling? = null
  private var trouble: Voice? = null
  /** The client ids of lines whose answer has not come whole yet. */
  private val open = ConcurrentHashMap.newKeySet<String>()

  fun listen(fn: (Now) -> Unit) {
    listeners.add(fn)
    fn(now)
  }

  fun unlisten(fn: (Now) -> Unit) {
    listeners.remove(fn)
  }

  private fun set(next: Now) {
    val out = if (dictating) next.copy(dictating = true) else next
    now = out
    main.post { listeners.toList().forEach { it(out) } }
  }

  val busy get() = now.phase == Phase.THINKING || now.phase == Phase.SPEAKING

  /** A new session: the screen he was called over replaces the last one. persona is the name that woke him, if one did. */
  fun begin(called: String? = null) {
    persona = called
    screen = null
    shot = null
    screenSent = false
    // A question he is still waiting on stays: the session may open again just to hear the answer.
    if (!busy && !now.asks) set(Now(Phase.RESTING, "", ""))
  }

  fun screen(read: ScreenRead) {
    screen = read.with(shot)
  }

  /** The screenshot, once it is small enough to go. It goes at once, so his line does not have to carry it. */
  fun shot(context: Context, picture: Picture) {
    shot = picture
    screen = screen?.with(picture) ?: ScreenRead(emptyList(), picture)
    if (!screenSent) voice.execute {
      try {
        val wire = HubLink.wire(context)
        HubLink.warm(wire)
        wire.near?.let { near -> picture.send(near) { data, type -> HubLink.picture(wire, near, data, type) } }
      } catch (_: Exception) {
        // It goes along with his line then.
      }
    }
  }

  /** Whether his replies are said, or only shown. Kept on the phone. */
  fun talkAloud(context: Context): Boolean =
    context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(ALOUD, true)

  /** Off ends the voice at once, also in the middle of a reply, and nothing asks for one until it is on again. */
  fun setTalkAloud(context: Context, on: Boolean) {
    context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(ALOUD, on).apply()
    if (!on) main.post {
      hushTrouble()
      telling?.takeIf { it.mine == turn && !it.stopped && !it.silent && (it.voice != null || !it.over) }?.let { hush(it) }
    }
  }

  fun micAllowed(context: Context) =
    context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

  /**
   * Listens for one line: the phone records until Endpoint hears the turn end, about a second of
   * real quiet after he spoke, and the hub transcribes the clip. Meanwhile the phone's own
   * recognizer hears the same audio, so his words show while he speaks.
   */
  fun hear(context: Context) {
    stopHearing()
    stopSpeaking()
    patience = false
    question = left?.takeIf { SystemClock.elapsedRealtime() - leftAt < OPEN_MS }
    if (!micAllowed(context)) {
      set(Now(Phase.TROUBLE, "", "Let me hear you first, sir: allow the microphone in the app."))
      return
    }
    // Listening for the answer to his question keeps the question on screen.
    asked = if (now.asks && now.reply.isNotEmpty() && now.phase != Phase.THINKING) now.reply else ""
    // Talking over a reply still being worked out replaces that line.
    if (now.phase == Phase.THINKING || telling?.over == false) turn++
    micLevel = 0f
    freshWords(context.applicationContext)
    Route.attach(context)
    Chime.play(Chime.Sound.LISTEN)
    Chime.ready()
    set(Now(Phase.LISTENING, "", asked, asks = asked.isNotEmpty()))
    throughHub(context.applicationContext)
  }

  /**
   * Listens for one line the same way, but hands the words to the app's field instead of sending
   * them. Never over a line he is still thinking about or saying. answers is the practice question
   * the line answers, if it does.
   */
  fun dictate(context: Context, patient: Boolean = false, answers: Question? = null, waitMs: Int = PATIENT_WAIT_MS) {
    if (busy || !micAllowed(context)) {
      main.post { dictated?.invoke("", null, null) }
      return
    }
    stopHearing()
    stopSpeaking()
    if (telling?.over == false) turn++
    dictation++
    dictating = true
    patience = patient
    patientWait = waitMs
    question = answers
    micLevel = 0f
    freshWords(context.applicationContext)
    Route.attach(context)
    Chime.play(Chime.Sound.LISTEN)
    Chime.ready()
    throughHub(context.applicationContext)
  }

  /** Ends dictation number `id` with its words, unless it was stopped or replaced since. */
  private fun dictatedNow(id: Int, text: String, why: String? = null, timed: Timed? = null) {
    if (!dictating || id != dictation) return
    dictating = false
    set(idle())
    dictated?.invoke(text.trim(), why, timed)
  }

  /** The field that asked for dictation went away: stop hearing for it, and keep nothing. */
  fun stopDictating() {
    if (dictating) stopHearing()
  }

  /** The words the hub says speech to text gets wrong, asked for again every few minutes. */
  private fun freshWords(context: Context) {
    val at = System.currentTimeMillis()
    if (at - wordsAt < WORDS_MS) return
    wordsAt = at
    voice.execute {
      try {
        HubLink.fetchWords(context)
      } catch (_: Exception) {
        // The last words the phone was given still hold.
      }
    }
  }

  fun stopHearing() {
    val wasDictating = dictating
    dictating = false
    stopLive()
    stopRecording = true
    recording = null
    micLevel = 0f
    // A dictation being transcribed is not a line he is thinking about: it ends here too.
    if (now.phase == Phase.LISTENING || (wasDictating && now.phase == Phase.THINKING)) set(Now(Phase.RESTING, "", now.reply, now.asks))
  }

  /** He tapped while being heard: what was said so far goes now, without waiting for the pause. */
  fun finishHearing() {
    if (now.phase != Phase.LISTENING) return
    if (recording != null) finishRecording = true
  }

  private fun idle() = Now(Phase.RESTING, "", asked, asks = asked.isNotEmpty())

  private fun heardLive() = listOf(settled, live).filter { it.isNotBlank() }.joinToString(" ").trim()

  private fun showLive(context: Context) {
    val text = heardLive()
    if (now.phase == Phase.LISTENING && text.isNotEmpty()) set(Now(Phase.LISTENING, words(context).fix(text), asked, asks = asked.isNotEmpty()))
  }

  private fun close(pipe: Array<ParcelFileDescriptor>) = pipe.forEach {
    try {
      it.close()
    } catch (_: IOException) {
      // Already closed.
    }
  }

  /** Hands what is recorded to whoever shows it. whole: from the start of the line, also what came before. */
  private fun feedTo(out: ParcelFileDescriptor, whole: Boolean) = synchronized(feeding) {
    feed = Feeder(ParcelFileDescriptor.AutoCloseOutputStream(out), if (whole) taken.toByteArray() else null)
  }

  /**
   * Shows his words in practice in the language the question expects: Google's speech model where the phone
   * has it, else the phone's own recognizer, which then hears the line from its start.
   */
  private fun startShowing(context: Context) {
    val language = question?.hear ?: return startLive(context)
    if (!PhoneModel.awake()) return startLive(context)
    val pipe = try {
      ParcelFileDescriptor.createPipe()
    } catch (_: IOException) {
      return
    }
    lateinit var m: PhoneModel
    m = PhoneModel(context, language, shown = { done, rest ->
      if (model === m) {
        settled = done
        live = rest
        showLive(context)
      }
    }, gone = {
      if (model === m) {
        stopLive()
        // The next one hears the line from its start, so what this one had would come twice.
        settled = ""
        live = ""
        if (now.phase == Phase.LISTENING && recording != null) startLive(context)
      }
    })
    model = m
    liveBy = PhoneModel.NAME
    source = pipe[0]
    feedTo(pipe[1], whole = true)
    m.start(pipe[0])
  }

  /**
   * Starts the phone's recognizer on a pipe the recording writes into. It only shows words; the
   * line that is sent comes from the hub. When it ends a piece on its own, a fresh one takes over.
   */
  private fun startLive(context: Context, again: Boolean = false) {
    val answering = question
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU || !SpeechRecognizer.isOnDeviceRecognitionAvailable(context)) return
    val pipe = try {
      ParcelFileDescriptor.createPipe()
    } catch (_: IOException) {
      return
    }
    val r = try {
      SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
    } catch (_: Exception) {
      close(pipe)
      return
    }
    recognizer = r
    liveBy = ANDROID
    source = pipe[0]
    val show = { if (recognizer === r) showLive(context) }
    val keep = { bundle: Bundle? ->
      val text = bundle?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.trim() ?: ""
      if (text.isNotEmpty()) settled = listOf(settled, text).filter { it.isNotBlank() }.joinToString(" ")
      live = ""
    }
    r.setRecognitionListener(object : RecognitionListener {
      override fun onReadyForSpeech(params: Bundle?) {}
      override fun onBeginningOfSpeech() {}
      override fun onRmsChanged(rmsdB: Float) {}
      override fun onBufferReceived(buffer: ByteArray?) {}
      override fun onEndOfSpeech() {}
      override fun onEvent(eventType: Int, params: Bundle?) {}

      override fun onPartialResults(partial: Bundle?) {
        if (recognizer !== r) return
        live = partial?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.trim() ?: return
        show()
      }

      override fun onSegmentResults(segment: Bundle) {
        if (recognizer !== r) return
        keep(segment)
        show()
      }

      override fun onEndOfSegmentedSession() {}

      override fun onResults(results: Bundle?) {
        if (recognizer !== r) return
        keep(results)
        show()
        stopLive()
        if (now.phase == Phase.LISTENING && recording != null) startLive(context, again = true)
      }

      override fun onError(error: Int) {
        if (recognizer !== r) return
        stopLive()
        // A pause with nothing recognised ends this recognizer, not the line: a fresh one goes on.
        val quiet = error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT
        if (quiet && now.phase == Phase.LISTENING && recording != null) startLive(context, again = true)
      }
    })
    val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
      .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
      .putExtra(RecognizerIntent.EXTRA_LANGUAGE, answering?.hear ?: "en-US")
      .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
      .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE, pipe[0])
      .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_CHANNEL_COUNT, 1)
      .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_ENCODING, AudioFormat.ENCODING_PCM_16BIT)
      .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_SAMPLING_RATE, RATE)
      .putExtra(RecognizerIntent.EXTRA_SEGMENTED_SESSION, RecognizerIntent.EXTRA_AUDIO_SOURCE)
    val bias = words(context).rights
    if (bias.isNotEmpty() && answering == null) intent.putStringArrayListExtra(RecognizerIntent.EXTRA_BIASING_STRINGS, ArrayList(bias))
    feedTo(pipe[1], whole = answering != null && !again)
    try {
      r.startListening(intent)
    } catch (_: Exception) {
      stopLive()
    }
  }

  private fun stopLive() {
    feed?.close()
    feed = null
    recognizer?.let {
      try {
        it.cancel()
        it.destroy()
      } catch (_: Exception) {
        // A recognizer that already died needs nothing more.
      }
    }
    recognizer = null
    model?.close()
    model = null
    try {
      source?.close()
    } catch (_: IOException) {
      // Nothing left to release.
    }
    source = null
  }

  /** Records until he stops talking, while the hub already writes down what he says. */
  private fun throughHub(context: Context) {
    set(Now(Phase.LISTENING, "", asked, asks = asked.isNotEmpty()))
    stopRecording = false
    finishRecording = false
    settled = ""
    live = ""
    val mine = turn
    val forField = dictating
    val id = dictation
    val answering = question
    synchronized(feeding) { taken = ByteArrayOutputStream() }
    val wire = try {
      HubLink.wire(context)
    } catch (e: Exception) {
      if (forField) dictatedNow(id, "") else trouble(context, e)
      return
    }
    val hearing = Hearing(go, wire, answering, plain = answering == null && !forField && !patience)
    val ahead = Ahead(begin = { goAhead(context, wire, hearing, it) }, drop = { letGo(wire, it) })
    val thread = Thread {
      val points = Points()
      try {
        heard(Thread.currentThread(), context, wire, hearing, ahead, answering, mine, forField, id, points)
      } finally {
        ahead.stop()
        hearing.close()
      }
    }
    recording = thread
    thread.start()
    hearing.open()
    startShowing(context)
  }

  private fun heard(
    me: Thread,
    context: Context,
    wire: Wire,
    hearing: Hearing,
    ahead: Ahead<Hearing.Sent>,
    answering: Question?,
    mine: Int,
    forField: Boolean,
    id: Int,
    points: Points,
  ) {
    val heard = try {
      record(me, context, answering, hearing, ahead)
    } catch (e: Exception) {
      Heard.Broken
    }
    // A newer line took over the microphone: this one is not his any more.
    if (recording !== me) return
    recording = null
    micLevel = 0f
    main.post { if (recording == null) stopLive() }
    if (forField && heard !is Heard.Clip) {
      val why = when (heard) {
        Heard.Silenced -> "Another app has the microphone, sir."
        Heard.Broken -> "I couldn't open the microphone, sir."
        else -> null
      }
      main.post { dictatedNow(id, "", why) }
      return
    }
    if (forField && (!dictating || id != dictation)) return
    val clip = when (heard) {
      is Heard.Clip -> heard
      Heard.Stopped -> return set(idle())
      Heard.Unheard -> return missed(context, "I didn't hear anything, sir.")
      Heard.Silenced -> return missed(context, "Another app has the microphone, sir.")
      Heard.Broken -> return missed(context, "I couldn't open the microphone, sir.")
    }
    points.mark("speech_end", clip.endedAt)
    points.mark("turn_end")
    Chime.play(Chime.Sound.DONE)
    val shown = now.heard
    // The screen may show what the hub read of the first half: only the phone's own words can stand in.
    val mineAlone = words(context).fix(heardLive())
    set(Now(Phase.THINKING, shown, "", queued = waiting))
    var heardBy = HubLink.HEARD_BY_HUB
    val own = {
      heardBy = HubLink.HEARD_BY_DEVICE
      if (answering != null) keepRecording(wire, mineAlone, clip.wav)
      Read(mineAlone, liveBy)
    }
    val read = try {
      val found = hearing.early.last(clip.stretch, EARLY_WAIT_MS) ?: inPractice(answering, mine) { hearing.read(clip.wav) }
      // Every speech to text of the hub heard nothing, and the phone did: an answer is never lost.
      if (answering != null && found.text.isEmpty() && mineAlone.isNotEmpty()) own() else found
    } catch (e: Exception) {
      // The hub could not hear it: what the phone heard itself still goes, if it heard anything,
      // and otherwise the clip waits for a hub that is only restarting.
      if (mineAlone.isNotEmpty()) own() else {
        try {
          if (e !is HubLink.Wait && answering == null) throw e
          patiently(mine, System.currentTimeMillis() + CLIP_PATIENCE_MS) { HubLink.transcribe(wire, clip.wav, answering) }
        } catch (e2: Exception) {
          if (forField) main.post { dictatedNow(id, "") } else if (mine == turn) trouble(context, e2)
          return
        }
      }
    }
    val text = read.text
    val at = if (read.at > 0) read.at else System.currentTimeMillis()
    points.mark("text", maxOf(at, clip.endedAt))
    val timed = if (answering == null || text.isEmpty()) null else Timed(read.by, clip.endedAt, maxOf(0, at - clip.endedAt))
    timed?.let { Log.i(TAG, "practice: words from ${it.by} ${it.wordsMs} ms after he stopped") }
    if (forField) {
      val fixed = if (text.isEmpty()) "" else words(context).fix(text)
      main.post { dictatedNow(id, fixed, timed = timed) }
      return
    }
    if (mine != turn) return
    if (text.isEmpty()) return missed(context, "I didn't catch that, sir.")
    val line = words(context).fix(text)
    val sent = ahead.take(text)?.let { counts(wire, it, line, clip.endedAt) }
    main.post {
      if (mine == turn) send(context, line, heardBy, timed, wire, points, sent) else sent?.grip?.cancel()
    }
  }

  /** Sends his line before he is surely done with it, null when it has to wait. Runs on the recording's thread and never blocks it. */
  private fun goAhead(context: Context, wire: Wire, hearing: Hearing, text: String): Hearing.Sent? {
    val base = wire.near ?: return null
    if (!hearing.takesAhead || waiting || open.isNotEmpty()) return null
    val line = HubLink.line(words(context).fix(text), persona, HubLink.HEARD_BY_HUB)
    val withScreen = if (screenSent) null else screen
    val grip = Wire.Grip()
    val answer = Answer(go) { on -> HubLink.follow(wire, line, withScreen, ahead = base, grip = grip, on = on) }
    return Hearing.Sent(line, base, grip, answer, System.currentTimeMillis())
  }

  /** He went on, or said something else: the line that went ahead never was. */
  private fun letGo(wire: Wire, sent: Hearing.Sent) = voice.execute {
    try {
      HubLink.settle(wire, sent.base, sent.line, keep = false)
    } catch (_: Exception) {
      // The hub lets go of it by itself.
    } finally {
      sent.grip.cancel()
    }
  }

  /** He is done and the line that went ahead is the one he said: the hub goes on with it. Null when it has to go again. Blocks. */
  private fun counts(wire: Wire, sent: Hearing.Sent, text: String, endedAt: Long): Hearing.Sent? {
    val line = sent.line.copy(text = text)
    val kept = try {
      HubLink.settle(wire, sent.base, line, keep = true, endedAgoMs = System.currentTimeMillis() - endedAt)
    } catch (_: Exception) {
      // Nobody knows whether the hub heard: the same line goes again, and it runs that once.
      sent.grip.cancel()
      return Hearing.Sent(line, sent.base, sent.grip, null, System.currentTimeMillis())
    }
    Log.i(TAG, "a line sent ahead was ${if (kept) "kept" else "gone"}")
    if (kept) return Hearing.Sent(line, sent.base, sent.grip, sent.answer, sent.at)
    sent.grip.cancel()
    return null
  }

  /** In practice the hub gets a moment to come back before the phone's own words stand in: they may be tidier than what he said. */
  private fun inPractice(answering: Question?, mine: Int, call: () -> Read): Read =
    if (answering == null) call() else patiently(mine, System.currentTimeMillis() + PRACTICE_PATIENCE_MS, call)

  private fun keepRecording(wire: Wire, text: String, wav: ByteArray) = voice.execute {
    try {
      HubLink.recording(wire, text, wav)
    } catch (_: Exception) {
      // How he said it is looked at another time.
    }
  }

  /** Asks the hub for the words so far, off the recording's path, and shows them when they come and nothing else does. */
  private fun readEarly(context: Context, answering: Question?, hearing: Hearing, stretch: Int, me: Thread, wav: () -> ByteArray) = voice.execute {
    val found = try {
      hearing.readEarly(wav)
    } catch (_: Exception) {
      null
    }
    hearing.early.came(stretch, found)
    if (found != null && found.text.isNotEmpty()) main.post {
      if (now.phase == Phase.LISTENING && recording === me && (answering != null || heardLive().isEmpty())) {
        set(Now(Phase.LISTENING, words(context).fix(found.text), asked, asks = asked.isNotEmpty()))
      }
    }
  }

  private const val RATE = 16000
  private const val PATIENT_QUIET_MS = 3_500
  private const val PATIENT_HOLD_MS = 5_000
  internal const val PATIENT_WAIT_MS = 12_000
  private const val ANDROID = "android"
  /** How long a practice question stays open for a line he says without naming it, as on the hub (practice.OPEN_S). */
  private const val OPEN_MS = 180_000L
  private const val EARLY_WAIT_MS = 3_000L
  private const val PRACTICE_PATIENCE_MS = 3_000L
  private const val TAG = "DiabloTalk"
  private const val WORDS_MS = 10 * 60_000L

  private fun words(context: Context) = HubLink.words(context)

  /** What one listen ended with: his words as a wav, or why there are none. */
  private sealed class Heard {
    class Clip(val wav: ByteArray, val endedAt: Long, val stretch: Int) : Heard()
    object Stopped : Heard()
    object Unheard : Heard()
    object Silenced : Heard()
    object Broken : Heard()
  }

  /**
   * Records 16 kHz mono PCM until Endpoint says the line is over: a second or so of real quiet
   * after he spoke, a little more after a filler, a tap, or minutes on end. The listening chime
   * is still sounding for the first LISTEN_MS, so it never counts as speech. The hub reads what he
   * said so far at every short pause: in practice that says when he is done, and an ordinary line that
   * is a short command ends sooner, one that leaves something open later.
   */
  @Suppress("MissingPermission")
  private fun record(me: Thread, context: Context, answering: Question?, hearing: Hearing, ahead: Ahead<Hearing.Sent>): Heard {
    val size = maxOf(AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), RATE / 5)
    val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, size)
    if (rec.state != AudioRecord.STATE_INITIALIZED) {
      rec.release()
      return Heard.Broken
    }
    val pcm = synchronized(feeding) { taken }
    val frame = ShortArray(RATE / 50) // 20 ms
    val bytes = ByteBuffer.allocate(frame.size * 2).order(ByteOrder.LITTLE_ENDIAN)
    val end = if (patience) Endpoint(quietMs = PATIENT_QUIET_MS, holdMs = PATIENT_HOLD_MS, waitMs = patientWait, chimeMs = Chime.LISTEN_MS.toInt())
    else Endpoint(chimeMs = Chime.LISTEN_MS.toInt())
    val early = hearing.early
    var wordsBefore = 0
    var why = "stopped"
    var peak = 0
    rec.startRecording()
    try {
      while (!stopRecording && recording === me) {
        val n = rec.read(frame, 0, frame.size)
        if (n <= 0) break
        var sum = 0.0
        bytes.clear()
        for (i in 0 until n) {
          val v = frame[i].toInt()
          sum += v.toDouble() * v
          if (v != 0) peak = maxOf(peak, kotlin.math.abs(v))
          bytes.putShort(frame[i])
        }
        synchronized(feeding) {
          pcm.write(bytes.array(), 0, n * 2)
          feed?.offer(bytes.array().copyOf(n * 2))
        }
        hearing.frame(bytes.array().copyOf(n * 2))
        val rms = sqrt(sum / n)
        micLevel = (rms / 3000.0).toFloat().coerceIn(0f, 1f)
        val heard = heardLive()
        val count = Endpoint.words(heard)
        val filler = count > 0 && Endpoint.endsOnFiller(heard)
        val step = end.frame(
          rms,
          n * 1000 / RATE,
          // Once the hub has read it all, a recognizer that only catches up says nothing new. A word well after the
          // last loud frame is him, speaking softly.
          newWords = count > wordsBefore && (early.holds(end.stretch) == null || end.sinceLoud >= Endpoint.LATE_WORD_MS),
          anyWords = count > 0,
          trailingFiller = filler,
          needed = hearing.ends(end, filler),
        )
        hearing.push(end.spoke, end.quiet)
        if (step == Endpoint.Step.GO) {
          val pause = if (answering == null && end.voiced > EarlyRead.LONG_MS) EarlyRead.LONG_PAUSE_MS else EarlyRead.PAUSE_MS
          if (early.due(end.spoke, end.quiet, end.stretch, count, pause)) readEarly(context, answering, hearing, end.stretch, me) { wav(synchronized(feeding) { pcm.toByteArray() }) }
          if (hearing.takesAhead) ahead.look(end.stretch, end.quiet, early.holds(end.stretch)?.text, filler || end.drawnOut, end.run)
        }
        wordsBefore = maxOf(wordsBefore, count)
        if (step == Endpoint.Step.UNHEARD) return if (peak == 0) Heard.Silenced else Heard.Unheard
        if (finishRecording) {
          why = "tap"
          break
        }
        if (step == Endpoint.Step.DONE) {
          why = if (end.totalMs >= Endpoint.MAX_MS) "cap" else "quiet ${end.quiet} ms"
          break
        }
      }
    } finally {
      try {
        rec.stop()
      } catch (_: IllegalStateException) {
        // Never started.
      }
      rec.release()
    }
    if (stopRecording || recording !== me) return Heard.Stopped
    Log.i(TAG, "heard ${end.totalMs} ms, ${pcm.size()} bytes, ended by $why")
    if (!end.spoke) return if (peak == 0) Heard.Silenced else Heard.Unheard
    return Heard.Clip(wav(pcm.toByteArray()), System.currentTimeMillis() - end.quiet, end.stretch)
  }

  /** Nothing came of a listen: say so out loud, with the low note, and show it. */
  private fun missed(context: Context, why: String) {
    set(Now(Phase.TROUBLE, "", why))
    sayTrouble(context, why)
  }

  private fun wav(pcm: ByteArray): ByteArray {
    val head = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
    head.put("RIFF".toByteArray()).putInt(36 + pcm.size).put("WAVE".toByteArray())
    head.put("fmt ".toByteArray()).putInt(16).putShort(1).putShort(1).putInt(RATE).putInt(RATE * 2).putShort(2).putShort(16)
    head.put("data".toByteArray()).putInt(pcm.size)
    return head.array() + pcm
  }

  /**
   * Sends a line, with the screen if it is the session's first, and shows and speaks the reply while it comes.
   * heardBy names what turned his speech into the words; a typed line has none. timed goes with an answer in practice.
   * sent is the line when it went ahead already.
   */
  fun send(context: Context, text: String, heardBy: String? = null, timed: Timed? = null) = send(context, text, heardBy, timed, null, null, null)

  private fun send(context: Context, text: String, heardBy: String?, timed: Timed?, wire: Wire?, points: Points?, sent: Hearing.Sent?) {
    val words = text.trim()
    if (words.isEmpty()) return
    stopHearing()
    stopSpeaking()
    val app = context.applicationContext
    val mine = ++turn
    asked = ""
    val withScreen = if (screenSent) null else screen
    screenSent = true
    val way = try {
      wire ?: HubLink.wire(app)
    } catch (e: Exception) {
      return trouble(app, e)
    }
    val t = Telling(mine, sent?.line ?: HubLink.line(words, persona, heardBy, timed), way, points)
    telling = t
    points?.mark("hub_sent", sent?.at ?: System.currentTimeMillis())
    HubLink.hold(app, t.line)
    set(Now(Phase.THINKING, words, "", queued = waiting))
    val to = persona
    voice.execute { hears(way, words, to, mine) }
    open.add(t.line.clientId)
    if (sent != null) return voice.execute { answer(app, t, withScreen, sent) {} }
    // The next line goes once the hub has this one, so two never overtake each other.
    work.execute {
      val taken = CountDownLatch(1)
      voice.execute { answer(app, t, withScreen, null, taken::countDown) }
      taken.await()
    }
  }

  /** Follows the answer to its end, asking again when it breaks off: the hub runs a line once however often it comes. Blocks. */
  private fun answer(app: Context, t: Telling, screen: ScreenRead?, sent: Hearing.Sent?, taken: () -> Unit) {
    var ahead = sent?.answer
    var tries = 0
    val on = { line: JSONObject ->
      taken()
      main.post { told(app, t, line) }
      Unit
    }
    try {
      val reply = patiently(t.mine, t.line.created + LINE_PATIENCE_MS) {
        if (tries++ > 0) main.post { t.before = t.said.toSet() }
        val first = ahead
        ahead = null
        if (first != null) first.follow(on) else HubLink.follow(t.wire, t.line, screen, on = on)
      }
      HubLink.release(app, t.line.clientId)
      t.line.timed?.let { Log.i(TAG, "practice: reply ${System.currentTimeMillis() - it.endedAt} ms after he stopped") }
      main.post { finish(app, t, reply) }
    } catch (e: Exception) {
      HubLink.release(app, t.line.clientId)
      main.post {
        t.over = true
        if (t.mine == turn && !t.stopped) {
          t.voice?.stop()
          report(t, "failed")
          trouble(app, e)
        }
      }
    } finally {
      open.remove(t.line.clientId)
      taken()
    }
  }

  /** One line of the answer as it came. */
  private fun told(app: Context, t: Telling, line: JSONObject) {
    if (t.mine != turn || t.over) return
    line.optString("persona").ifBlank { null }?.let { persona = it }
    val text = line.optString("say").trim()
    val key = Thought.key(text)
    if (key.isEmpty() || key in t.before) return
    t.said.add(key)
    t.points?.mark("first_sentence")
    val opening = line.optBoolean("intro")
    t.text = if (opening) t.text.ifEmpty { text } else if (t.real) t.text + " " + text else text
    if (!opening) t.real = true
    if (t.stopped) {
      if (now.phase == Phase.RESTING) set(now.copy(reply = t.text))
      return
    }
    set(Now(Phase.SPEAKING, now.heard, t.text))
    speak(app, t, Lines.Piece(Spoken.plain(text), line.optString("expressive")))
  }

  private fun speak(app: Context, t: Telling, piece: Lines.Piece) {
    if (t.silent || t.stopped || !talkAloud(app)) return
    val voice = t.voice ?: sayer(app, t).also { t.voice = it }
    voice.add(piece)
  }

  /** The reply is whole: its last words are what counts, and what was not said of it yet still is. */
  private fun finish(app: Context, t: Telling, reply: HubLink.Reply) {
    t.over = true
    t.hub = reply.timing
    if (t.mine != turn) return
    reply.persona?.let { persona = it }
    left = reply.question
    leftAt = SystemClock.elapsedRealtime()
    t.text = if (reply.quiet) "" else reply.text.ifBlank { "Done, sir." }
    t.asks = reply.asks
    if (t.stopped) {
      if (now.phase == Phase.RESTING) set(now.copy(reply = t.text, asks = t.asks))
      return
    }
    val (rest, cued) = when {
      t.text.isEmpty() -> "" to ""
      !t.real -> t.text to reply.expressive
      reply.rest != null -> reply.rest to reply.restExpressive
      else -> Spoken.unsaid(t.text, t.said) to ""
    }
    val words = Spoken.upTo(Spoken.plain(rest), SPOKEN_MAX)
    if (t.text.isNotEmpty()) set(Now(Phase.SPEAKING, now.heard, t.text, t.asks))
    Spoken.pieces(words).forEach { speak(app, t, Lines.Piece(it, if (reply.id == null) cued else "", reply.id)) }
    t.voice?.end() ?: settled(t, spoken = false)
  }

  /** He has said it, or it is there to read: the talk rests, and after a question he listens for the answer by himself. */
  private fun settled(t: Telling, spoken: Boolean) {
    if (t.mine != turn || t.told || !t.over) return
    t.told = true
    t.points?.mark("end")
    report(t, if (spoken) "done" else "shown")
    set(Now(Phase.RESTING, now.heard, t.text, t.asks, spoken))
    if (!t.asks) return
    // A beat after he stops; one that was only shown is read first.
    val wait = if (spoken || t.text.isEmpty()) AGAIN_MS else minOf(READ_MS + t.text.length * PER_CHAR_MS, MAX_READ_MS)
    main.postDelayed({ if (t.mine == turn && now.phase == Phase.RESTING && now.reply == t.text) again?.invoke() }, wait)
  }

  /** The voice of one reply, and what the talk does as it sounds. */
  private fun sayer(app: Context, t: Telling): Voice = Voice(speaker, app, object : Voice.Events {
    override fun ready() {
      t.points?.mark("tts_ready")
    }

    override fun started() {
      t.points?.mark("first_audio")
    }

    override fun line(count: Int) {
      speaker.place?.sound?.felt?.firstOrNull()?.let { felt = HeadRig.Felt(persona ?: "diablo", it.second, SystemClock.uptimeMillis(), reply = true) }
    }

    override fun resting(yes: Boolean) {
      if (t.mine != turn || t.over) return
      if (yes && now.phase == Phase.SPEAKING) set(now.copy(phase = Phase.THINKING))
      if (!yes && now.phase == Phase.THINKING) set(now.copy(phase = Phase.SPEAKING))
    }

    override fun lost() = stopSpeaking()

    override fun done(whole: Boolean) {
      val torn = t.voice?.torn == true
      t.voice?.stop()
      t.voice = null
      t.silent = true
      settled(t, spoken = whole && !torn)
    }

    override fun mute() {
      // His voice could not be made: the reply shows, and the low note says it is there to read.
      Chime.play(Chime.Sound.NEVER)
      done(false)
    }
  }) { piece, grip -> fetch(t.wire, piece, grip, t.line.clientId) }

  private fun fetch(wire: Wire, piece: Lines.Piece, grip: Wire.Grip, client: String?, readMs: Int = SPEECH_MS): Sound {
    val who = persona
    return Sound(piece.text).also { sound ->
      voice.execute {
        try {
          HubLink.speech(wire, piece, who, sound, client, readMs, grip)
        } catch (e: Exception) {
          if (!grip.gone) Log.w(TAG, "a line could not be said: ${e.message}")
        }
      }
    }
  }

  /** The rest of it is only shown. */
  private fun hush(t: Telling) {
    t.silent = true
    t.voice?.stop()
    t.voice = null
    if (now.phase == Phase.THINKING && now.reply.isNotEmpty()) set(now.copy(phase = Phase.SPEAKING))
    settled(t, spoken = false)
  }

  /** Where the time of a spoken turn went, for the hub's log. It never matters to the turn. */
  private fun report(t: Telling, outcome: String) {
    val points = t.points?.all ?: return
    if (t.line.heardBy == null) return
    voice.execute {
      try {
        HubLink.timing(t.wire, points, t.hub, outcome)
      } catch (_: Exception) {
        // An older hub does not take them from a phone.
      }
    }
  }

  /** The face answers his line while the reply is worked on. A hub that cannot say leaves it as it was. */
  private fun hears(wire: Wire, line: String, to: String?, mine: Int) {
    val who = to ?: "diablo"
    val feeling = try {
      HubLink.feeling(wire, line, who)
    } catch (_: Exception) {
      return
    }
    main.post {
      val still = mine == turn && now.phase == Phase.THINKING && who == (persona ?: "diablo")
      if (feeling.isNotEmpty() && still) felt = HeadRig.Felt(who, feeling, SystemClock.uptimeMillis(), reply = false)
    }
  }

  /** What goes on, as the drawn face sees it. */
  internal fun signal(): HeadRig.Signal {
    val place = if (now.phase == Phase.SPEAKING) speaker.place else null
    val (saying, part) = place?.let { HeadRig.saying(it.sound.felt, it.sound.share(it.at)) } ?: ("" to 0)
    return HeadRig.Signal(
      when (now.phase) {
        Phase.RESTING -> "asleep"
        Phase.LISTENING -> "listening"
        Phase.THINKING -> "thinking"
        Phase.SPEAKING -> "speaking"
        Phase.TROUBLE -> "trouble"
      },
      saying, "$turn/${place?.sound?.words?.length ?: 0}/$part", felt,
    )
  }

  private val waiters = AtomicInteger(0)

  /** True while a line or a clip waits for a hub; a line said meanwhile waits behind it. */
  private val waiting get() = waiters.get() > 0

  /**
   * Runs a call to the hub until it goes through, trying again while no hub can take it, sooner
   * at first since a restart takes seconds. Gives up at `until` with the last reason.
   */
  private fun <T> patiently(mine: Int, until: Long, call: () -> T): T {
    var pause = FIRST_PAUSE_MS
    var counted = false
    try {
      while (true) {
        try {
          return call()
        } catch (e: HubLink.Wait) {
          if (System.currentTimeMillis() + pause > until) throw e
          if (!counted) {
            counted = true
            waiters.incrementAndGet()
          }
          main.post { if (mine == turn && now.phase == Phase.THINKING && !now.queued) set(now.copy(queued = true)) }
          Thread.sleep(pause)
          pause = minOf(pause * 2, MAX_PAUSE_MS)
        }
      }
    } finally {
      if (counted) waiters.decrementAndGet()
      main.post { if (mine == turn && now.queued) set(now.copy(queued = false)) }
    }
  }

  /**
   * Sends the lines left on disk by a run of the app that ended before a hub took them, oldest
   * first, behind any line on its way now. Their replies are in the chat; none is spoken this late.
   */
  fun resume(context: Context) {
    val app = context.applicationContext
    if (!HubLink.paired(app)) return
    work.execute {
      val wire = HubLink.wire(app)
      for (line in HubLink.held(app).filter { it.clientId !in open }) {
        if (System.currentTimeMillis() >= line.created + LINE_PATIENCE_MS) {
          HubLink.release(app, line.clientId)
          continue
        }
        try {
          patiently(-1, line.created + LINE_PATIENCE_MS) { HubLink.chat(wire, line) }
        } catch (_: HubLink.Wait) {
          // Still no hub: it stays on disk for the next start.
          return@execute
        } catch (_: Exception) {
          // The hub refused it for good.
        }
        HubLink.release(app, line.clientId)
      }
    }
  }

  private fun trouble(context: Context, e: Exception) {
    val why = (e as? HubLink.Failure)?.message ?: "That failed, sir."
    set(Now(Phase.TROUBLE, now.heard, why))
    sayTrouble(context, why)
  }

  /**
   * A failure is heard, not only shown, since the screen may be off: the low note at once, then
   * the line in his voice when the hub can still render it.
   */
  private fun sayTrouble(context: Context, why: String) {
    Route.attach(context)
    Chime.play(Chime.Sound.NEVER)
    val app = context.applicationContext
    main.post { speakTrouble(app, why) }
  }

  private fun speakTrouble(app: Context, why: String) {
    if (!talkAloud(app) || now.phase != Phase.TROUBLE || now.reply != why) return
    val wire = try {
      HubLink.wire(app)
    } catch (_: Exception) {
      return
    }
    hushTrouble()
    trouble = Voice(speaker, app, object : Voice.Events {}) { piece, grip -> fetch(wire, piece, grip, null, TROUBLE_SPEECH_MS) }.apply {
      add(Lines.Piece(Spoken.plain(why)))
      end()
    }
  }

  private fun hushTrouble() {
    trouble?.stop()
    trouble = null
  }

  /** Whether his mouth follows how loud he is: always, so it stays shut while a reply only shows. */
  fun voiceMeasured(): Boolean = now.phase == Phase.SPEAKING

  /** How loud his voice is at this moment of the reply, 0 to 1, for the halo and his mouth. */
  fun voiceLevel(): Float = speaker.level

  private const val FIRST_PAUSE_MS = 1_000L
  private const val MAX_PAUSE_MS = 15_000L
  private const val LINE_PATIENCE_MS = 30 * 60_000L
  private const val CLIP_PATIENCE_MS = 2 * 60_000L
  private const val PREFS = "diablo-assist"
  private const val ALOUD = "talk_aloud"
  private const val SPEECH_MS = 60_000
  private const val TROUBLE_SPEECH_MS = 8_000
  private const val AGAIN_MS = 350L

  /** He was sent away: whatever he was hearing, thinking or saying ends here, and a late reply stays unsaid. */
  fun quiet() {
    turn++
    asked = ""
    left = null
    stopHearing()
    stopSpeaking()
    set(Now(Phase.RESTING, "", ""))
  }

  /** He falls silent at once. A reply still on its way goes on in writing. */
  fun stopSpeaking() {
    hushTrouble()
    val t = telling?.takeIf { it.mine == turn && it.text.isNotEmpty() && !it.told && !it.stopped }
    if (t != null) {
      t.stopped = true
      t.voice?.stop()
      t.voice = null
      report(t, "cut")
    }
    speaker.stop()
    if (now.phase == Phase.SPEAKING || now.phase == Phase.THINKING && now.reply.isNotEmpty()) set(now.copy(phase = Phase.RESTING))
  }

  private const val SPOKEN_MAX = 3800

  /**
   * His reply as the card shows it: bold stays bold, the other markdown marks go, links keep
   * their words and list lines get a dot.
   */
  fun readable(text: String): CharSequence {
    val lines = text.trim().lines().filter { !it.trim().startsWith("```") }.map { line ->
      line
        .replace(Regex("^#{1,6}\\s+"), "")
        .replace(Regex("^\\s*[-*+]\\s+(\\[[ xX]]\\s+)?"), "\u2022 ")
        .replace(Regex("^>\\s?"), "")
        .replace(Regex("\\[([^\\]]+)]\\([^)]+\\)"), "$1")
        .replace("`", "")
    }
    val out = android.text.SpannableStringBuilder()
    val bold = Regex("\\*\\*(.+?)\\*\\*|__(.+?)__")
    lines.forEachIndexed { i, line ->
      if (i > 0) out.append('\n')
      var at = 0
      for (m in bold.findAll(line)) {
        out.append(line.substring(at, m.range.first).replace(Regex("(?<!\\w)[*_](\\S(?:.*?\\S)?)[*_](?!\\w)"), "$1"))
        val start = out.length
        out.append(m.groupValues[1].ifEmpty { m.groupValues[2] })
        out.setSpan(android.text.style.StyleSpan(android.graphics.Typeface.BOLD), start, out.length, android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        at = m.range.last + 1
      }
      out.append(line.substring(at).replace(Regex("(?<!\\w)[*_](\\S(?:.*?\\S)?)[*_](?!\\w)"), "$1"))
    }
    return out
  }
}

/**
 * Hands recorded frames to the live recognizer on a thread of its own. When the recognizer falls
 * behind, frames are dropped, so the recording never waits on it. first is what was recorded before,
 * which it hears at once; then there is room for the half minute it may need to catch up.
 */
private class Feeder(private val out: OutputStream, first: ByteArray? = null) {
  private val frames = ArrayBlockingQueue<ByteArray>(if (first == null) 100 else 1_500)
  @Volatile private var open = true

  init {
    Thread {
      try {
        if (first != null) out.write(first)
        while (open) {
          val frame = frames.take()
          if (frame.isEmpty()) break
          out.write(frame)
        }
      } catch (_: Exception) {
        // The recognizer closed its end or the feed was closed: nothing more to hand over.
      } finally {
        open = false
        try {
          out.close()
        } catch (_: IOException) {
          // Already closed by the other side.
        }
      }
    }.apply { isDaemon = true }.start()
  }

  fun offer(frame: ByteArray) {
    if (open) frames.offer(frame)
  }

  fun close() {
    open = false
    frames.clear()
    frames.offer(ByteArray(0))
  }
}
