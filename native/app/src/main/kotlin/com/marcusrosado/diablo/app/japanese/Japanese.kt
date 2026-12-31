package com.marcusrosado.diablo.app.japanese

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.Asking
import com.marcusrosado.diablo.app.chat.Bubble
import com.marcusrosado.diablo.app.chat.Settled
import com.marcusrosado.diablo.app.chat.Voiced
import com.marcusrosado.diablo.app.chat.Yours
import com.marcusrosado.diablo.app.home.LocalNav
import com.marcusrosado.diablo.app.home.LocalSplit
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.Doing
import com.marcusrosado.diablo.core.room.*
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import kotlinx.coroutines.delay
import com.marcusrosado.diablo.core.room.Open as Asked

const val HINT = "Give me a hint"
const val UNKNOWN = "I don't know"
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
            if (open != null && round.asking) AnswerComposer(open)
            else Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Fault(lesson.fault)
                BigButton(if (round != null) S.Learn.resume else S.Learn.start, Modifier.fillMaxWidth(), enabled = coach != null && !lesson.busy, glyph = Glyph.PLAY) { lesson.start() }
            }
        },
        first = {
            if (coach == null) Waits() else if (round != null) {
                Pips(round)
                if (open != null) Question(open, round, coach)
                round.tone?.takeIf { it.result.isNotEmpty() || open == null }?.let { Told(it, coach.standard) }
                round.was?.let { was -> Settled(was.line, was.meaning, was.right, judged = true) { was.before?.let { from -> was.shade?.takeIf { it != from }?.let { Change(from, it) } } } }
            } else {
                coach.last?.let { Recap(it) }
                if (coach.last == null && words?.words.isNullOrEmpty()) Alone(Doing.RESTING, S.Learn.empty)
                if (coach.last == null && words != null && words.words.isNotEmpty()) Mosaic(words)
            }
        },
        second = {
            if (round != null) {
                val said = exchangesOf(round.lines + listOfNotNull(live?.let { Spoken(true, it.text, "", it.id, null) }))
                said.forEachIndexed { i, x -> Said(x, x.persona ?: round.persona, named = x.mine.isNotEmpty() || said.getOrNull(i - 1)?.his.isNullOrEmpty()) }
            } else if (coach?.last != null && words != null && words.words.isNotEmpty()) Mosaic(words)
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
    val shown = pips.takeLast(40)
    Beads(shown.map { it.ink }, Modifier.semantics { contentDescription = S.Learn.question(round.results.size + 1, round.size) }, now = shown.indexOf(Pip.NOW))
}

@Composable
private fun Question(open: Asked, round: Round, coach: Coach) {
    val voice = LocalDiablo.current.lesson.voice
    val ink = open.shade?.ink ?: Tint.sub
    Asking(ink) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Say(S.Learn.ask(open.ask, coach.language), Type.row.strong, Modifier.weight(1f))
            if (open.ask != "say") IconButton(if (voice.playing == "q:${open.id}") Glyph.STOP else Glyph.SPEAKER, S.Learn.playOne(open.big), tint = Tint.text) { voice.toggle("q:${open.id}", open.question.ifEmpty { open.big }, round.persona) }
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
        Spot(from.ink, 12.dp)
        Icon(Glyph.CHEVRON, tint = Tint.text, size = 14.dp)
        Spot(to.ink, 12.dp)
    }
}

@Composable
private fun Said(x: Exchange, who: String?, named: Boolean) {
    val voice = LocalDiablo.current.lesson.voice
    if (x.mine.isNotEmpty()) Yours { most -> Bubble(Modifier.widthIn(max = most), edge = x.verdict?.ink) { Say(x.mine, Type.chat) } }
    if (x.his.isNotEmpty()) Voiced(who, named = named) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Say(x.his, Type.chat, Modifier.weight(1f))
            IconButton(if (voice.playing == "x:${x.key}") Glyph.STOP else Glyph.PLAY, S.Learn.play, tint = Tint.sub) { voice.toggle("x:${x.key}", x.his, x.persona) }
        }
    }
}

@Composable
private fun Recap(last: Last) {
    val at = LocalDateTime.ofInstant(Instant.ofEpochSecond(last.at.toLong()), ZoneId.systemDefault())
    val all = (last.right + last.missed).coerceAtLeast(1)
    Card(Modifier.fillMaxWidth(), gap = 16.dp) {
        Row(horizontalArrangement = Arrangement.spacedBy(18.dp), verticalAlignment = Alignment.CenterVertically) {
            Ring(last.right / all.toFloat(), Tint.green, size = 104.dp, thick = 13.dp, rest = if (last.missed > 0) Tint.red else Tint.press, shares = true) { Figure("${last.right}", "/$all", size = 32) }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Say(S.Learn.last, Type.title)
                Say("${dayTitle(at.toLocalDate(), LocalDate.now())}, ${S.Learn.minutes((last.seconds / 60).toInt())}", Type.sub.quiet)
            }
        }
        Entries(last.moved.map { m -> Entry(m.word, listOf(m.reading.takeIf { it != m.word }.orEmpty(), m.meaning).filter { it.isNotEmpty() }.joinToString("  "), lines = 1, trail = { Change(m.from, m.to) }) }, flat = true)
    }
}

val ORDER = listOf(Shade.GREEN, Shade.YELLOW, Shade.RED, Shade.NEW)

@Composable
fun ShadeBar(words: WordList, tall: Dp) = Split(ORDER.map { it.ink to words.of(it).size.toFloat() }.filter { it.second > 0 }, tall = tall)

@Composable
private fun Mosaic(words: WordList) {
    val sheet = LocalSheet.current
    var shade by rememberSaveable { mutableStateOf<Shade?>(null) }
    var whole by rememberSaveable { mutableStateOf(false) }
    val list = remember(words, shade) { if (shade == null) listOf(Shade.RED, Shade.YELLOW).flatMap(words::of).ifEmpty { words.words } else words.of(shade!!) }
    Card(Modifier.fillMaxWidth(), gap = 14.dp) {
        Figure("${words.words.size}", S.Learn.words.lowercase(), size = 48)
        ShadeBar(words, 26.dp)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            for (one in ORDER) {
                val n = words.of(one).size
                Option(one == shade, one.ink, Modifier.weight(1f), enabled = n > 0, onClick = { shade = if (one == shade) null else one }) {
                    Say("$n", Type.row.strong.tabular.ink(if (n > 0) one.ink else Tint.dim))
                    Say(S.Learn.shades.getValue(one), Type.small.quiet, lines = 1)
                }
            }
        }
        Flow(gap = 7.dp) {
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
        Modifier.clip(Shape.field).background(ink.wash).drawBehind { if (days > 0f) drawRect(ink, Offset(0f, size.height - 4.dp.toPx()), androidx.compose.ui.geometry.Size(size.width * days, 4.dp.toPx())) }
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
        IconButton(if (voice.playing == key) Glyph.STOP else Glyph.SPEAKER, S.Learn.playOne(w.word), tint = Tint.text, fill = Tint.press) { voice.toggle(key, w.word, null) }
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Beads(List(words.need) { if (it < w.days) w.shade.ink else Tint.press }, Modifier.weight(1f))
        Say(S.Learn.days(minOf(w.days, words.need), words.need), Type.sub.quiet)
    }
    words.off[w.word]?.let { kind -> S.Learn.off[kind]?.let { Say(it, Type.row.strong.ink(Tint.trouble)) } }
}

@Composable
private fun AnswerComposer(open: Asked) {
    val lesson = LocalDiablo.current.lesson
    val mike = rememberMike(lesson, { lesson.fault = S.Voice.mic }, lesson::quiet) { if (!lesson.busy) lesson.hear(open) }
    val held = lesson.held
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Chip(S.Learn.hint, Modifier.weight(1f), enabled = !lesson.busy, glyph = Glyph.BULB) { lesson.answer(open, HINT) }
            Chip(S.Learn.unknown, Modifier.weight(1f), enabled = !lesson.busy, glyph = Glyph.QUESTION) { lesson.answer(open, UNKNOWN) }
        }
        Composer(
            held?.text ?: lesson.draft,
            { next ->
                lesson.takeBack()
                lesson.draft = next
            },
            S.Learn.placeholder, onSend = { if (lesson.held != null) lesson.sendHeld(open) else lesson.type(open) }, busy = lesson.busy, mike = mike, fault = lesson.fault, onFault = { lesson.fault = null }, onTouch = lesson::takeBack,
        )
    }
}
