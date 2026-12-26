package com.marcusrosado.diablo.app.japanese

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.Hears
import com.marcusrosado.diablo.app.chat.Mic
import com.marcusrosado.diablo.app.home.LocalNav
import com.marcusrosado.diablo.app.home.LocalSplit
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.room.*
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import kotlinx.coroutines.delay
import com.marcusrosado.diablo.core.room.Open as Asked

private const val HINT = "Give me a hint"
private const val UNKNOWN = "I don't know"
private const val TILES = 60

@Composable
fun rememberCoach(): Coach? {
    val tick = pick { it.practice }
    val raw = room("coach", "/v1/coach", "coach", tick).data
    return remember(raw) { readCoach(raw) }
}

@Composable
fun rememberWords(asked: Any? = null): WordList? {
    val raw = room("coach-words", "/v1/coach/words", "coach", asked).data
    return remember(raw) { readWordList(raw) }
}

@Composable
fun Japanese(onBack: () -> Unit) {
    val diablo = LocalDiablo.current
    val lesson = diablo.lesson
    val coach = rememberCoach()
    val words = rememberWords(coach?.round?.open == null)
    val round = coach?.round
    val open = round?.open
    val sheet = LocalSheet.current
    val nav = LocalNav.current
    val split = LocalSplit.current
    val live = pick { it.practiceLive }
    Listening(round)
    LaunchedEffect(round?.lines) { diablo.engine.heardWords(round?.lines?.mapNotNull { it.clientId }?.toSet()) }
    val others = lesson.other
    val met = remember { others }
    LaunchedEffect(others) { if (others != met && !split) nav.home() }
    RoomPage(
        coach?.language ?: S.japanese, onBack,
        actions = {
            if (round != null && (round.asking || open != null)) Chip(S.Learn.stop, enabled = !lesson.busy, glyph = Glyph.STOP) { lesson.stop() }
            IconButton(Glyph.SLIDERS, S.Learn.settings) { sheet.open { SettingsSheet() } }
        },
        foot = {
            if (open != null && round.asking) AnswerBar(open)
            else Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                lesson.fault?.let { Say(it, Type.sub.strong.ink(Tint.attention)) }
                BigButton(if (round != null) S.Learn.resume else S.Learn.start, Modifier.fillMaxWidth(), enabled = coach != null && !lesson.busy, glyph = Glyph.PLAY) { lesson.start() }
            }
        },
        first = {
            if (round != null) {
                Pips(round)
                if (open != null) Question(open, round, coach)
                round.tone?.takeIf { it.result.isNotEmpty() || open == null }?.let { Told(it, coach.standard) }
                round.was?.let { Before(it) }
            } else {
                coach?.last?.let { Recap(it) }
                if (coach != null && coach.last == null && words?.words.isNullOrEmpty()) Say(S.Learn.empty, Type.head, Modifier.padding(vertical = 24.dp))
                if (words != null && words.words.isNotEmpty()) Share(words)
            }
        },
        second = {
            if (round != null) {
                val said = exchangesOf(round.lines + listOfNotNull(live?.let { Spoken(true, it.text, "", it.id, null) }))
                if (said.isNotEmpty()) Said(said)
            } else if (words != null && words.words.isNotEmpty()) Mosaic(words)
        },
    )
}

@Composable
private fun Listening(round: Round?) {
    val diablo = LocalDiablo.current
    val lesson = diablo.lesson
    val io by diablo.choices.io
    val open = round?.open
    var here by remember { mutableStateOf(false) }
    LifecycleResumeEffect(Unit) {
        here = true
        onPauseOrDispose {
            here = false
            lesson.quiet()
        }
    }
    val view = LocalView.current
    val awake = here && io.speaking && io.handsFree && open != null
    DisposableEffect(awake) {
        view.keepScreenOn = awake
        onDispose { view.keepScreenOn = false }
    }
    LaunchedEffect(open?.id, io.speaking) { if (open != null && io.speaking) lesson.arrive() }
    val ready = here && io.speaking && diablo.ear.allowed && lesson.owed && round?.asking == true && open != null && !lesson.voice.saying && !lesson.busy && lesson.draft.isBlank() && lesson.held == null && diablo.ear.phase == null
    LaunchedEffect(ready, open?.id) {
        if (!ready || open == null) return@LaunchedEffect
        delay(lesson.due() + SETTLE_MS)
        lesson.hear(open, auto = true)
    }
    val heard = diablo.ear.words
    LaunchedEffect(heard) { if (open != null && diablo.ear.owner === lesson && lesson.confirms(open, heard)) diablo.ear.finish() }
}

private val Pip.ink: Color
    get() = when (this) {
        Pip.RIGHT -> Tint.green
        Pip.HELP -> Tint.yellow
        Pip.MISSED -> Tint.red
        Pip.NOW -> Tint.text
        Pip.LATER -> Tint.press
    }

@Composable
private fun Pips(round: Round) {
    val pips = pipsOf(round)
    if (pips.isEmpty()) return
    Row(Modifier.fillMaxWidth().semantics { contentDescription = S.Learn.question(round.results.size + 1, round.size) }, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        for (pip in pips.takeLast(40)) Box(Modifier.weight(1f).height(10.dp).clip(CircleShape).let { if (pip == Pip.NOW) it.border(2.dp, Tint.text, CircleShape) else it.background(pip.ink) })
    }
}

@Composable
private fun Question(open: Asked, round: Round, coach: Coach) {
    val voice = LocalDiablo.current.lesson.voice
    val ink = open.shade?.ink ?: Tint.sub
    Column(
        Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised).background(Brush.verticalGradient(listOf(ink.copy(alpha = 0.16f), Color.Transparent))).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Say(S.Learn.ask(open.ask, coach.language), Type.row.strong, Modifier.weight(1f))
            if (open.ask != "say") IconButton(if (voice.playing == "q:${open.id}") Glyph.STOP else Glyph.SPEAKER, S.Learn.playOne(open.big), fill = Tint.press, size = 44.dp) { voice.toggle("q:${open.id}", open.question.ifEmpty { open.big }, round.persona) }
        }
        val tone = round.tone?.takeIf { it.result.isEmpty() }
        val pitch = open.pitch
        val spelt = pitch != null && pitch.joinToString("") { p -> p.moras.joinToString("") { it.kana } } == open.big
        if (tone != null || !spelt) Column {
            if (open.reading.isNotEmpty() && open.reading != open.big && pitch == null && tone == null) Say(open.reading, Type.row.quiet)
            Fit(open.big, Type.number(if (open.big.length > 14) 30 else if (open.big.length > 7) 40 else 54), Modifier.fillMaxWidth(), least = 20)
        }
        if (open.small.isNotEmpty()) Say(open.small, Type.row.quiet)
        if (tone != null) ToneView(tone, coach.standard) else if (pitch != null) Pitch(pitch, ink)
    }
}

@Composable
private fun Told(tone: Tone, standard: String?) {
    Card(Modifier.fillMaxWidth()) {
        Say(listOf(tone.line, tone.meaning).filter { it.isNotEmpty() }.joinToString("  "), Type.row.quiet)
        ToneView(tone, standard)
    }
}

@Composable
fun Change(from: Shade, to: Shade, tall: Dp = 32.dp) {
    Row(
        Modifier.height(tall).clip(CircleShape).background(Brush.horizontalGradient(listOf(from.ink.copy(alpha = 0.24f), to.ink.copy(alpha = 0.36f)))).padding(horizontal = 12.dp)
            .semantics(mergeDescendants = true) { contentDescription = S.Learn.moved(S.Learn.shades.getValue(from), S.Learn.shades.getValue(to)) },
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(9.dp),
    ) {
        Box(Modifier.size(12.dp).background(from.ink, CircleShape))
        Icon(Glyph.CHEVRON, tint = Tint.text, size = 14.dp, weight = 2.6f)
        Box(Modifier.size(12.dp).background(to.ink, CircleShape))
    }
}

@Composable
private fun Before(was: Was) {
    val ink = if (was.right) Tint.green else Tint.red
    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min).clip(Shape.card).background(ink.copy(alpha = 0.13f)), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.width(5.dp).fillMaxHeight().background(ink))
        Column(Modifier.weight(1f).padding(16.dp)) {
            Say(was.line, Type.title)
            if (was.meaning.isNotEmpty()) Say(was.meaning, Type.sub.quiet)
        }
        val to = was.shade
        val from = was.before
        Box(Modifier.padding(end = 16.dp)) {
            if (from != null && to != null && from != to) Change(from, to) else Icon(if (was.right) Glyph.CHECK else Glyph.CLOSE, tint = ink, weight = 2.8f)
        }
    }
}

@Composable
private fun Said(said: List<Exchange>) {
    val voice = LocalDiablo.current.lesson.voice
    Card(Modifier.fillMaxWidth(), gap = 16.dp) {
        for (x in said) Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Box(Modifier.width(4.dp).fillMaxHeight().background(x.verdict?.ink ?: Tint.hisLine, CircleShape))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                if (x.mine.isNotEmpty()) Say(x.mine, Type.body.strong.quiet)
                if (x.his.isNotEmpty()) Say(x.his, Type.chat)
            }
            if (x.his.isNotEmpty()) IconButton(if (voice.playing == "x:${x.key}") Glyph.STOP else Glyph.PLAY, S.Learn.play, tint = Tint.sub, size = 40.dp, icon = 17.dp) { voice.toggle("x:${x.key}", x.his, x.persona) }
        }
    }
}

@Composable
private fun Recap(last: Last) {
    val at = LocalDateTime.ofInstant(Instant.ofEpochSecond(last.at.toLong()), ZoneId.systemDefault())
    val all = (last.right + last.missed).coerceAtLeast(1)
    Card(Modifier.fillMaxWidth(), gap = 16.dp) {
        Row(horizontalArrangement = Arrangement.spacedBy(18.dp), verticalAlignment = Alignment.CenterVertically) {
            Score(last.right, last.missed) {
                Row(verticalAlignment = Alignment.Bottom) {
                    Say("${last.right}", Type.number(32))
                    Say("/$all", Type.row.quiet, Modifier.padding(bottom = 4.dp))
                }
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Say(S.Learn.last, Type.title)
                Say("${dayTitle(at.toLocalDate(), LocalDate.now())}, ${S.Learn.minutes((last.seconds / 60).toInt())}", Type.sub.quiet)
            }
        }
        for (m in last.moved) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.weight(1f)) {
                Say(m.word, Type.title)
                Say(listOf(m.reading.takeIf { it != m.word }.orEmpty(), m.meaning).filter { it.isNotEmpty() }.joinToString("  "), Type.sub.quiet, lines = 1)
            }
            Change(m.from, m.to)
        }
    }
}

@Composable
fun Score(right: Int, missed: Int, size: Dp = 104.dp, thick: Dp = 13.dp, content: @Composable BoxScope.() -> Unit) {
    val all = (right + missed).coerceAtLeast(1)
    val at = eased(right / all.toFloat()) * grown()
    Box(Modifier.size(size), contentAlignment = Alignment.Center) {
        androidx.compose.foundation.Canvas(Modifier.fillMaxSize()) {
            val t = thick.toPx()
            val box = androidx.compose.ui.geometry.Size(this.size.width - t, this.size.height - t)
            val from = Offset(t / 2, t / 2)
            val stroke = androidx.compose.ui.graphics.drawscope.Stroke(t)
            val gap = if (right > 0 && missed > 0) 4f else 0f
            drawArc(if (missed > 0) Tint.red else Tint.press, -90f + 360f * at + gap / 2, 360f * (1 - at) - gap, false, from, box, style = stroke)
            drawArc(Tint.green, -90f + gap / 2, (360f * at - gap).coerceAtLeast(0f), false, from, box, style = stroke)
        }
        content()
    }
}

val ORDER = listOf(Shade.GREEN, Shade.YELLOW, Shade.RED, Shade.NEW)

@Composable
fun ShadeBar(words: WordList, tall: Dp, modifier: Modifier = Modifier) {
    val grow = grown()
    Row(modifier.fillMaxWidth().height(tall).graphicsLayer { scaleX = 0.6f + 0.4f * grow; alpha = grow; transformOrigin = androidx.compose.ui.graphics.TransformOrigin(0f, 0.5f) }, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        for (shade in ORDER) {
            val n = words.of(shade).size
            if (n > 0) Box(Modifier.weight(n.toFloat()).fillMaxHeight().clip(Shape.tick).background(shade.ink))
        }
    }
}

@Composable
private fun Share(words: WordList) {
    Card(Modifier.fillMaxWidth(), gap = 14.dp) {
        Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            Say("${words.words.size}", Type.number(48))
            Say(S.Learn.words.lowercase(), Type.sub.quiet, Modifier.padding(bottom = 9.dp))
        }
        ShadeBar(words, 26.dp)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            for (shade in ORDER) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Box(Modifier.size(11.dp).background(shade.ink, CircleShape))
                Say("${words.of(shade).size}", Type.row.strong.tabular)
                Say(S.Learn.shades.getValue(shade), Type.small.quiet)
            }
        }
    }
}

@Composable
private fun Mosaic(words: WordList) {
    val sheet = LocalSheet.current
    var shade by rememberSaveable { mutableStateOf<Shade?>(null) }
    var whole by rememberSaveable { mutableStateOf(false) }
    val list = remember(words, shade) { if (shade == null) listOf(Shade.RED, Shade.YELLOW, Shade.NEW, Shade.GREEN).flatMap(words::of) else words.of(shade!!) }
    Titled(S.Learn.words) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (one in listOf(null) + ORDER.filter { words.of(it).isNotEmpty() }) {
                val on = one == shade
                val ink = one?.ink ?: Tint.text
                Row(
                    Modifier.height(38.dp).clip(Shape.control).background(if (on) ink.copy(alpha = 0.24f) else Tint.press).clickable(role = Role.Tab) { shade = one }.padding(horizontal = 14.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp),
                ) {
                    if (one != null) Box(Modifier.size(9.dp).background(ink, CircleShape))
                    Say(one?.let(S.Learn.shades::getValue) ?: S.Learn.all, Type.sub.strong.ink(if (on) Tint.text else Tint.sub))
                }
            }
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            for (w in if (whole) list else list.take(TILES)) WordTile(w, words.need) { sheet.open { WordSheet(w, words) } }
            if (!whole && list.size > TILES) Chip(S.Learn.more(list.size - TILES)) { whole = true }
        }
    }
}

@Composable
fun WordTile(w: Word, need: Int, onClick: () -> Unit) {
    val ink = w.shade.ink
    val days = (w.days / need.coerceAtLeast(1).toFloat()).coerceIn(0f, 1f)
    Box(
        Modifier.clip(Shape.field).background(ink.copy(alpha = 0.18f)).drawBehind { if (days > 0f) drawRect(ink, Offset(0f, size.height - 4.dp.toPx()), androidx.compose.ui.geometry.Size(size.width * days, 4.dp.toPx())) }
            .clickable(onClickLabel = w.meaning, role = Role.Button, onClick = onClick).padding(horizontal = 14.dp, vertical = 11.dp),
    ) { Say(w.word, Type.row.strong.ink(ink)) }
}

@Composable
private fun ColumnScope.WordSheet(w: Word, words: WordList) {
    val voice = LocalDiablo.current.lesson.voice
    val key = "w:${w.word}"
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            if (w.reading != w.word) Say(w.reading, Type.row.quiet)
            Fit(w.word, Type.number(46).ink(w.shade.ink))
            Say(w.meaning, Type.title)
        }
        IconButton(if (voice.playing == key) Glyph.STOP else Glyph.SPEAKER, S.Learn.playOne(w.word), fill = Tint.press, size = 56.dp) { voice.toggle(key, w.word, null) }
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        repeat(words.need) { Box(Modifier.weight(1f).height(12.dp).background(if (it < w.days) w.shade.ink else Tint.press, CircleShape)) }
        Say(S.Learn.days(minOf(w.days, words.need), words.need), Type.sub.quiet, Modifier.padding(start = 8.dp))
    }
    words.off[w.word]?.let { kind -> S.Learn.off[kind]?.let { Say(it, Type.row.strong.ink(Tint.trouble)) } }
}

@Composable
private fun AnswerBar(open: Asked) {
    val diablo = LocalDiablo.current
    val lesson = diablo.lesson
    val ear = diablo.ear
    val mine = ear.owner === lesson
    val hears = ear.phase.takeIf { mine }
    val may = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { if (it) lesson.tapMic(open) else lesson.fault = S.Voice.mic }
    val held = lesson.held
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        lesson.fault?.let { Say(it, Type.sub.strong.ink(Tint.attention)) }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Quick(S.Learn.hint, Tint.yellow, Glyph.BULB, !lesson.busy, Modifier.weight(1f)) { lesson.answer(open, HINT) }
            Quick(S.Learn.unknown, Tint.red, Glyph.QUESTION, !lesson.busy, Modifier.weight(1f)) { lesson.answer(open, UNKNOWN) }
        }
        Row(Modifier.fillMaxWidth().heightIn(min = 56.dp).clip(Shape.composer).background(Tint.raised).padding(start = 18.dp, end = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f).padding(vertical = 14.dp)) {
                when {
                    held != null -> Say(held.text, Type.row, Modifier.fillMaxWidth().clickable { lesson.takeBack() })
                    lesson.busy -> Dots(Tint.thinking, Modifier.padding(vertical = 7.dp))
                    hears != null -> Say(ear.words.ifEmpty { S.Learn.listening }, if (ear.words.isEmpty()) Type.row.quiet else Type.row)
                    else -> {
                        if (lesson.draft.isEmpty()) Say(S.Learn.placeholder, Type.row.dim, lines = 1)
                        BasicTextField(
                            lesson.draft, { lesson.draft = it }, Modifier.fillMaxWidth(), textStyle = Type.row, cursorBrush = SolidColor(Tint.listening), maxLines = 3,
                            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send), keyboardActions = KeyboardActions(onSend = { lesson.type(open) }),
                        )
                    }
                }
            }
            when {
                held != null -> IconButton(Glyph.SEND, S.send, fill = Tint.text, tint = Tint.bg, size = 44.dp) { lesson.sendHeld(open) }
                hears == null && lesson.draft.isNotBlank() -> IconButton(Glyph.SEND, S.send, fill = Tint.text, tint = Tint.bg, size = 44.dp, enabled = !lesson.busy) { lesson.type(open) }
                else -> {
                    if (hears != null) IconButton(Glyph.CLOSE, S.cancel, size = 44.dp) { lesson.quiet() }
                    Mic(hears) { if (hears != Hears.THINKING && !lesson.busy) if (ear.allowed) lesson.tapMic(open) else may.launch(Manifest.permission.RECORD_AUDIO) }
                }
            }
        }
    }
}

@Composable
private fun Quick(label: String, ink: Color, glyph: Glyph, enabled: Boolean, modifier: Modifier, onClick: () -> Unit) {
    Row(
        modifier.height(44.dp).clip(Shape.control).background(ink.copy(alpha = 0.16f)).clickable(enabled = enabled, role = Role.Button, onClick = onClick),
        horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally), verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(glyph, tint = ink, size = 18.dp)
        Say(label, Type.body.strong.ink(ink), lines = 1)
    }
}
