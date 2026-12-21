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
import java.io.File
import java.io.IOException
import java.io.OutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.sqrt

/**
 * One conversation with him on the phone, shared by the assistant session and the overlay so a
 * turn keeps going when the session closes. Voice first: a session opens listening, what he
 * hears goes to the hub with the screen, and the reply is shown and spoken in his own voice, the
 * one the hub renders for the desk, never a voice Android picks.
 */
object Talk {
  enum class Phase { RESTING, LISTENING, THINKING, SPEAKING, TROUBLE }

  /**
   * asks: the reply waits on Marcus. spoken: he said it aloud, so it was heard, not only read.
   * queued: his line waits for a hub that is down or restarting, and goes by itself once one is back.
   * dictating: what is heard goes into the app's field as text, not to him.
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

  private var screen: ScreenRead? = null
  private var shot: String? = null
  /** The screen goes with the first line of a session only; later lines are about the talk. */
  private var screenSent = false
  private var turn = 0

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
  private var envelope: FloatArray? = null
  /** What the one who is on feels through the reply being said, and about the line it heard or is about to say. */
  @Volatile private var feelings: List<Pair<Float, String>> = emptyList()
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
  private val player = Player(AudioAttributes.USAGE_ASSISTANT)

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
    screen = read.withShot(shot)
  }

  fun shot(jpeg: String) {
    shot = jpeg
    screen = screen?.withShot(jpeg)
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
    if (now.phase == Phase.THINKING) turn++
    micLevel = 0f
    freshWords(context.applicationContext)
    Route.attach(context)
    Chime.play(Chime.Sound.LISTEN)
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
    dictation++
    dictating = true
    patience = patient
    patientWait = waitMs
    question = answers
    micLevel = 0f
    freshWords(context.applicationContext)
    Route.attach(context)
    Chime.play(Chime.Sound.LISTEN)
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

  /** Records until he stops talking, then the hub transcribes the clip. */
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
    val early = answering?.let { EarlyRead() }
    synchronized(feeding) { taken = ByteArrayOutputStream() }
    if (answering != null) voice.execute {
      try {
        HubLink.warm(context)
        early?.reached()
      } catch (_: Exception) {
        // Nothing is read early then, and the whole clip goes to whichever hub answers.
      }
    }
    val thread = Thread {
      val me = Thread.currentThread()
      val heard = try {
        record(me, context, answering, early)
      } catch (e: Exception) {
        Heard.Broken
      }
      // A newer line took over the microphone: this one is not his any more.
      if (recording !== me) return@Thread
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
        return@Thread
      }
      if (forField && (!dictating || id != dictation)) return@Thread
      val clip = when (heard) {
        is Heard.Clip -> heard
        Heard.Stopped -> {
          set(idle())
          return@Thread
        }
        Heard.Unheard -> return@Thread missed(context, "I didn't hear anything, sir.")
        Heard.Silenced -> return@Thread missed(context, "Another app has the microphone, sir.")
        Heard.Broken -> return@Thread missed(context, "I couldn't open the microphone, sir.")
      }
      Chime.play(Chime.Sound.DONE)
      val shown = now.heard
      // In practice the screen may show what the hub read of the first half: only the phone's own words can stand in.
      val mineAlone = if (answering == null) shown else words(context).fix(heardLive())
      set(Now(Phase.THINKING, shown, "", queued = waiting))
      var heardBy = HubLink.HEARD_BY_HUB
      val own = {
        heardBy = HubLink.HEARD_BY_DEVICE
        if (answering != null) keepRecording(context, mineAlone, clip.wav)
        Read(mineAlone, liveBy)
      }
      val read = try {
        val found = early?.last(clip.stretch, EARLY_WAIT_MS) ?: inPractice(answering, mine) { HubLink.transcribe(context, clip.wav, answering) }
        // Every speech to text of the hub heard nothing, and the phone did: an answer is never lost.
        if (answering != null && found.text.isEmpty() && mineAlone.isNotEmpty()) own() else found
      } catch (e: Exception) {
        // The hub could not hear it: what the phone heard itself still goes, if it heard anything,
        // and otherwise the clip waits for a hub that is only restarting.
        if (mineAlone.isNotEmpty()) own() else {
          try {
            if (e !is HubLink.Wait && answering == null) throw e
            patiently(mine, System.currentTimeMillis() + CLIP_PATIENCE_MS) { HubLink.transcribe(context, clip.wav, answering) }
          } catch (e2: Exception) {
            if (forField) main.post { dictatedNow(id, "") } else if (mine == turn) trouble(context, e2)
            return@Thread
          }
        }
      }
      val text = read.text
      val at = if (read.at > 0) read.at else System.currentTimeMillis()
      val timed = if (answering == null || text.isEmpty()) null else Timed(read.by, clip.endedAt, maxOf(0, at - clip.endedAt))
      timed?.let { Log.i(TAG, "practice: words from ${it.by} ${it.wordsMs} ms after he stopped") }
      if (forField) {
        val fixed = if (text.isEmpty()) "" else words(context).fix(text)
        main.post { dictatedNow(id, fixed, timed = timed) }
        return@Thread
      }
      if (mine != turn) return@Thread
      if (text.isEmpty()) missed(context, "I didn't catch that, sir.") else main.post { if (mine == turn) send(context, words(context).fix(text), heardBy, timed) }
    }
    recording = thread
    thread.start()
    startShowing(context)
  }

  /** In practice the hub gets a moment to come back before the phone's own words stand in: they may be tidier than what he said. */
  private fun inPractice(answering: Question?, mine: Int, call: () -> Read): Read =
    if (answering == null) call() else patiently(mine, System.currentTimeMillis() + PRACTICE_PATIENCE_MS, call)

  private fun keepRecording(context: Context, text: String, wav: ByteArray) = voice.execute {
    try {
      HubLink.recording(context, text, wav)
    } catch (_: Exception) {
      // How he said it is looked at another time.
    }
  }

  /** Asks the hub for the words so far, off the recording's path, and shows them when they come. */
  private fun readEarly(context: Context, answering: Question, early: EarlyRead, stretch: Int, wav: ByteArray) = voice.execute {
    val found = try {
      HubLink.readEarly(context, wav, answering)
    } catch (_: Exception) {
      null
    }
    early.came(stretch, found)
    if (found != null && found.text.isNotEmpty()) main.post {
      if (now.phase == Phase.LISTENING && question === answering && recording != null) {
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
   * is still sounding for the first LISTEN_MS, so it never counts as speech. In practice early has
   * the hub read what he said so far at every short pause, and what it read says when he is done.
   */
  @Suppress("MissingPermission")
  private fun record(me: Thread, context: Context, answering: Question?, early: EarlyRead?): Heard {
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
        val rms = sqrt(sum / n)
        micLevel = (rms / 3000.0).toFloat().coerceIn(0f, 1f)
        val heard = heardLive()
        val count = Endpoint.words(heard)
        val step = end.frame(
          rms,
          n * 1000 / RATE,
          // Once the hub has read it all, a recognizer that only catches up says nothing new. A word well after the
          // last loud frame is him, speaking softly.
          newWords = count > wordsBefore && (early?.holds(end.stretch) == null || end.sinceLoud >= Endpoint.LATE_WORD_MS),
          anyWords = count > 0,
          trailingFiller = count > 0 && Endpoint.endsOnFiller(heard),
          needed = early?.quiet(end.stretch),
        )
        if (answering != null && early != null && step == Endpoint.Step.GO && early.due(end.spoke, end.quiet, end.stretch, count)) {
          readEarly(context, answering, early, end.stretch, wav(pcm.toByteArray()))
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
   * Sends a line, with the screen if it is the session's first, and shows and speaks the reply.
   * heardBy names what turned his speech into the words; a typed line has none. timed goes with an answer in practice.
   */
  fun send(context: Context, text: String, heardBy: String? = null, timed: Timed? = null) {
    val line = text.trim()
    if (line.isEmpty()) return
    stopHearing()
    stopSpeaking()
    val app = context.applicationContext
    val mine = ++turn
    asked = ""
    val withScreen = if (screenSent) null else screen
    screenSent = true
    val out = HubLink.line(line, persona, heardBy, timed)
    HubLink.hold(app, out)
    set(Now(Phase.THINKING, line, "", queued = waiting))
    val to = persona
    voice.execute { hears(app, line, to, mine) }
    work.execute {
      val reply = try {
        patiently(mine, out.created + LINE_PATIENCE_MS) { HubLink.chat(app, out, withScreen) }
      } catch (e: Exception) {
        HubLink.release(app, out.clientId)
        if (mine == turn) trouble(app, e)
        return@execute
      }
      HubLink.release(app, out.clientId)
      if (mine != turn) return@execute
      reply.persona?.let { persona = it }
      timed?.let { Log.i(TAG, "practice: reply ${System.currentTimeMillis() - it.endedAt} ms after he stopped") }
      left = reply.question
      leftAt = SystemClock.elapsedRealtime()
      main.post { say(app, if (reply.quiet) "" else reply.text.ifBlank { "Done, sir." }, reply.asks, mine, reply.id) }
    }
  }

  /** The face answers his line while the reply is worked on. A hub that cannot say leaves it as it was. */
  private fun hears(context: Context, line: String, to: String?, mine: Int) {
    val who = to ?: "diablo"
    val feeling = try {
      HubLink.feeling(context, line, who)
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
    val (saying, part) = if (now.phase == Phase.SPEAKING) HeadRig.saying(feelings, player.share) else "" to 0
    return HeadRig.Signal(
      when (now.phase) {
        Phase.RESTING -> "asleep"
        Phase.LISTENING -> "listening"
        Phase.THINKING -> "thinking"
        Phase.SPEAKING -> "speaking"
        Phase.TROUBLE -> "trouble"
      },
      saying, "$turn/$part", felt,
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
      for (line in HubLink.held(app)) {
        if (System.currentTimeMillis() >= line.created + LINE_PATIENCE_MS) {
          HubLink.release(app, line.clientId)
          continue
        }
        try {
          patiently(-1, line.created + LINE_PATIENCE_MS) { HubLink.chat(app, line, null) }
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
    val mine = turn
    val app = context.applicationContext
    voice.execute {
      val wav = try {
        HubLink.speech(app, Spoken.plain(why), persona, readMs = TROUBLE_SPEECH_MS)
      } catch (_: Exception) {
        return@execute
      }
      val file = File(app.cacheDir, "diablo-trouble.wav").apply { writeBytes(wav) }
      main.post {
        if (mine == turn && now.phase == Phase.TROUBLE && now.reply == why) play(app, file, {}, {})
      }
    }
  }

  /**
   * Speaks the reply in the voice the hub renders and shows it the moment the sound starts, so the
   * words and his voice arrive together. Without the voice, the reply shows silently.
   */
  private fun say(context: Context, reply: String, asks: Boolean, mine: Int, id: Long? = null) {
    if (mine != turn) return
    val heard = now.heard
    val show = {
      if (mine == turn && now.phase == Phase.THINKING) set(Now(Phase.SPEAKING, heard, reply, asks))
    }
    val done = { spoken: Boolean ->
      main.post {
        show()
        if (mine == turn && now.phase == Phase.SPEAKING && now.reply == reply) {
          set(Now(Phase.RESTING, now.heard, reply, asks, spoken))
          // He asked something: he listens for the answer by himself, a beat after he stops.
          if (asks) main.postDelayed({ if (mine == turn && now.phase == Phase.RESTING && now.reply == reply) again?.invoke() }, AGAIN_MS)
        }
      }
      Unit
    }
    val words = spoken(Spoken.plain(reply))
    if (words.isEmpty()) {
      done(false)
      return
    }
    voice.execute {
      if (mine != turn) return@execute
      val file = try {
        var track = emptyList<Pair<Float, String>>()
        val wav = HubLink.speech(context, words, persona, message = id) { track = it }
        if (mine != turn) return@execute
        feelings = track
        track.firstOrNull()?.let { felt = HeadRig.Felt(persona ?: "diablo", it.second, SystemClock.uptimeMillis(), reply = true) }
        envelope = envelopeOf(wav)
        File(context.cacheDir, "diablo-reply.wav").apply { writeBytes(wav) }
      } catch (e: Exception) {
        null
      }
      main.post {
        if (mine != turn || now.phase != Phase.THINKING) return@post
        if (file == null) {
          // His voice could not be made: the reply shows, and the low note says it is there to read.
          Chime.play(Chime.Sound.NEVER)
          done(false)
        } else {
          play(context, file, show, done)
        }
      }
    }
  }

  private fun play(context: Context, file: File, started: () -> Unit, done: (Boolean) -> Unit) =
    player.play(context, file, started, lost = { stopSpeaking() }, done = done)

  /** Whether the reply playing now has a measured loudness for voiceLevel. */
  fun voiceMeasured(): Boolean = player.playing && envelope != null

  /** How loud his voice is at this moment of the reply, 0 to 1, for the halo and his mouth. */
  fun voiceLevel(): Float {
    val env = envelope ?: return 0f
    val at = player.position ?: return 0f
    val i = at / ENV_MS
    return if (i in env.indices) env[i] else 0f
  }

  private const val FIRST_PAUSE_MS = 1_000L
  private const val MAX_PAUSE_MS = 15_000L
  private const val LINE_PATIENCE_MS = 30 * 60_000L
  private const val CLIP_PATIENCE_MS = 2 * 60_000L
  private const val ENV_MS = 40
  private const val TROUBLE_SPEECH_MS = 8_000
  private const val AGAIN_MS = 350L

  /** The loudness of a 16 bit wav in steps of ENV_MS, scaled so the loudest step is 1. */
  private fun envelopeOf(wav: ByteArray): FloatArray? {
    if (wav.size < 12) return null
    val b = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
    var at = 12
    var rate = 24000
    var channels = 1
    while (at + 8 <= wav.size) {
      val kind = String(wav, at, 4, Charsets.US_ASCII)
      val size = b.getInt(at + 4).let { if (it < 0 || it > wav.size - at - 8) wav.size - at - 8 else it }
      val body = at + 8
      if (kind == "fmt " && size >= 16) {
        channels = maxOf(1, b.getShort(body + 2).toInt())
        rate = b.getInt(body + 4)
      } else if (kind == "data") {
        val end = body + size
        val per = maxOf(1, rate * ENV_MS / 1000 * channels)
        val steps = ArrayList<Float>()
        var i = body
        while (i + 2 <= end) {
          var sum = 0.0
          var n = 0
          while (n < per && i + 2 <= end) {
            val v = b.getShort(i).toDouble()
            sum += v * v
            i += 2
            n++
          }
          steps.add(sqrt(sum / maxOf(n, 1)).toFloat())
        }
        val top = steps.maxOrNull() ?: return null
        if (top <= 0f) return null
        return FloatArray(steps.size) { (steps[it] / top).coerceIn(0f, 1f) }
      }
      at = body + size + (size and 1)
    }
    return null
  }

  /** He was sent away: whatever he was hearing, thinking or saying ends here, and a late reply stays unsaid. */
  fun quiet() {
    turn++
    asked = ""
    left = null
    stopHearing()
    stopSpeaking()
    set(Now(Phase.RESTING, "", ""))
  }

  fun stopSpeaking() {
    player.stop()
    if (now.phase == Phase.SPEAKING) set(now.copy(phase = Phase.RESTING))
  }

  private const val SPOKEN_MAX = 3800

  /** The hub renders at most 4000 characters: a longer reply is said up to the last full sentence that fits. */
  private fun spoken(words: String): String = Spoken.upTo(words, SPOKEN_MAX)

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
