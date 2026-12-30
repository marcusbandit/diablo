package com.marcusrosado.diablo.app.chat

import android.content.ClipData
import androidx.activity.compose.PredictiveBackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.Image
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.toClipEntry
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.assist.Aloud
import com.marcusrosado.diablo.core.chat.Doing
import com.marcusrosado.diablo.core.chat.Words
import com.marcusrosado.diablo.core.chat.arrange
import com.marcusrosado.diablo.core.chat.firstUnread
import com.marcusrosado.diablo.core.chat.linkTo
import com.marcusrosado.diablo.core.chat.liveLine
import com.marcusrosado.diablo.core.chat.plain
import com.marcusrosado.diablo.core.chat.receiptFor
import com.marcusrosado.diablo.core.chat.turnSince
import com.marcusrosado.diablo.core.engine.Link
import com.marcusrosado.diablo.core.engine.Shown
import com.marcusrosado.diablo.core.engine.ShownState
import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.hub.MAIN
import com.marcusrosado.diablo.core.hub.NO_WORDS
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.launch

private val NONE = emptyList<Shown>()

@Composable
fun TalkPane(modifier: Modifier = Modifier, section: String = MAIN, hint: String = S.Chat.talkTo("Diablo"), seeing: Boolean = true, asks: Boolean = true, where: List<String> = emptyList(), onTyping: (Boolean) -> Unit = {}, top: @Composable () -> Unit) {
    val diablo = LocalDiablo.current
    val engine = diablo.engine
    val edges = LocalEdges.current
    val scope = rememberCoroutineScope()
    val sheet = LocalSheet.current
    val keys = LocalSoftwareKeyboardController.current
    val ready = pick { it.ready }
    val lines = pick { it.lines[section] ?: NONE }
    val mark = pick { it.unread[section] }
    val busy = pick { it.busy }
    val turns = pick { it.turns }
    val since = turnSince(busy, turns, section)
    val now = rememberNow(if (since != null) 1_000 else 30_000)
    var fresh by remember(section) { mutableStateOf<Long?>(null) }
    LaunchedEffect(section, mark) { if (mark != null) fresh = mark }
    val rows = remember(lines, fresh) { arrange(lines, firstUnread(lines, fresh)) }
    val receipt = remember(lines, since) { receiptFor(lines, since) }
    val list = rememberLazyListState()
    val atEnd by remember { derivedStateOf { list.firstVisibleItemIndex == 0 && list.firstVisibleItemScrollOffset < 80 } }
    var focused by remember { mutableStateOf<Long?>(null) }
    var picture by remember { mutableStateOf<Attached?>(null) }
    val quietLive = lines.lastOrNull { it.state == ShownState.LIVE }
    val working = since != null && quietLive?.text.isNullOrBlank()
    val newest = lines.lastOrNull()?.key
    var last by remember(section) { mutableStateOf(newest) }

    LaunchedEffect(seeing, atEnd, section) { engine.look("talk", section, seeing, atEnd) }
    LaunchedEffect(newest, working) {
        val mine = lines.lastOrNull()?.role == "user"
        if (newest != last || working) if (atEnd || mine || list.firstVisibleItemIndex <= 2) list.animateScrollToItem(0)
        last = newest
    }
    val online = pick { it.link == Link.ONLINE }
    LaunchedEffect(list, section, online) {
        var more = online
        snapshotFlow { list.layoutInfo.let { (it.visibleItemsInfo.lastOrNull()?.index ?: 0) >= it.totalItemsCount - 8 && it.totalItemsCount > 0 } }.distinctUntilChanged().collect { near ->
            while (near && more && list.layoutInfo.let { (it.visibleItemsInfo.lastOrNull()?.index ?: 0) >= it.totalItemsCount - 8 }) {
                more = engine.older(section)
                delay(250)
            }
        }
    }
    val doer = remember(section) {
        val reply = { line: Shown -> diablo.drafts.change(section) { it.copy(reply = linkTo(line)) } }
        Doer(
            section,
            onHold = { line -> sheet.open { close -> LineSheet(line, reply, close) } },
            onReply = reply,
            onQuote = { id ->
                scope.launch {
                    var at = engine.state.value.lines[section].orEmpty().asReversed().indexOfFirst { it.id == id }
                    var tries = 0
                    while (at < 0 && tries++ < 8 && engine.older(section)) at = engine.state.value.lines[section].orEmpty().asReversed().indexOfFirst { it.id == id }
                    if (at < 0) return@launch
                    focused = id
                    delay(50)
                    list.animateScrollToItem(at, -120)
                    delay(1_600)
                    focused = null
                }
            },
            onPicture = {
                keys?.hide()
                picture = it
            },
        )
    }

    Box(modifier.fillMaxSize().background(Tint.bg)) {
        Column(Modifier.fillMaxSize().aboveKeys().padding(start = edges.left, end = edges.right)) {
            top()
            Box(Modifier.weight(1f).fillMaxWidth()) {
                if (ready && lines.isEmpty() && !working) Greeting()
                else LazyColumn(
                    Modifier.fillMaxSize().semantics { contentDescription = Words.name(null) }, list, reverseLayout = true,
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 18.dp), horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    if (working) item("work") { Working(liveLine(busy, turns, now, section).orEmpty(), quietLive, quietLive?.persona, Modifier.widthIn(max = MOST)) }
                    itemsIndexed(lines.asReversed(), key = { _, l -> l.key }, contentType = { _, l -> l.role }) { back, line ->
                        val i = lines.lastIndex - back
                        if (!(working && line === quietLive)) rows.getOrNull(i)?.let { Line(line, it, receipt == line.key, now, focused != null && focused == line.id, doer, Modifier.widthIn(max = MOST)) }
                    }
                }
                val away by remember { derivedStateOf { list.firstVisibleItemIndex > 2 } }
                androidx.compose.animation.AnimatedVisibility(away, Modifier.align(Alignment.BottomEnd).padding(12.dp), enter = androidx.compose.animation.fadeIn(), exit = androidx.compose.animation.fadeOut()) {
                    IconButton(Glyph.DOWN, S.Chat.latest, tint = Tint.text, fill = Tint.press) { scope.launch { list.animateScrollToItem(0) } }
                }
            }
            Column(Modifier.align(Alignment.CenterHorizontally).widthIn(max = MOST + 32.dp).padding(horizontal = 12.dp).padding(bottom = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (asks) AskChip()
                ChatComposer(section, hint, where = where, working = since != null, onFocus = onTyping) { scope.launch { list.scrollToItem(0) } }
            }
        }
        picture?.let { Viewer(it) { picture = null } }
    }
}

private val MOST = 680.dp

@Composable
private fun AskChip() {
    val asks = rememberAsks()
    if (asks.isEmpty()) return
    val sheet = LocalSheet.current
    Row(
        Modifier.clip(Shape.control).background(Tint.attention).clickable(role = Role.Button) {
            sheet.open { close -> if (asks.size == 1) AskSheet(asks[0], null, close) else AsksSheet(close) }
        }.padding(horizontal = 14.dp, vertical = 9.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(Glyph.QUESTION, tint = Tint.attentionInk, size = 18.dp)
        Say(if (asks.size == 1) asks[0].question else S.needs(asks.size), Type.sub.strong.ink(Tint.attentionInk), lines = 1)
    }
}

@Composable
fun AsksSheet(close: () -> Unit) {
    val asks = rememberAsks()
    LaunchedEffect(asks.isEmpty()) { if (asks.isEmpty()) close() }
    Say(S.needs, Type.title)
    asks.forEachIndexed { i, ask ->
        if (i > 0) Box(Modifier.fillMaxWidth().height(1.dp).background(Tint.line))
        AskRow(ask)
    }
}

@Composable
private fun Greeting() {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(18.dp, Alignment.CenterVertically)) {
        Head(Doing.RESTING, "diablo", size = 104.dp)
        Say(S.Chat.greeting, Type.head.copy(textAlign = TextAlign.Center))
    }
}

@Composable
private fun ColumnScope.LineSheet(line: Shown, reply: (Shown) -> Unit, close: () -> Unit) {
    val diablo = LocalDiablo.current
    val context = LocalContext.current
    val clip = LocalClipboard.current
    val scope = rememberCoroutineScope()
    val words = if (line.text == NO_WORDS) "" else plain(line.text)
    val waits = line.clientId.takeIf { line.id == null }
    val act = { run: () -> Unit ->
        run()
        close()
    }
    if (words.isNotEmpty()) Say(words, Type.sub.quiet, lines = 2)
    Column(Modifier.padding(horizontal = 0.dp)) {
        if (line.id != null) Do(Glyph.REPLY, S.Chat.reply) { act { reply(line) } }
        if (words.isNotEmpty()) Do(Glyph.COPY, S.Chat.copy) { act { scope.launch { clip.setClipEntry(ClipData.newPlainText("Diablo", words).toClipEntry()) } } }
        if (line.role == "assistant" && line.id != null && words.isNotEmpty()) Do(Glyph.SPEAKER, S.Chat.readAloud) { act { Aloud.replay(context, Aloud.Reply(line.id!!, line.text, line.persona, System.currentTimeMillis())) } }
        if (waits != null && (line.state == ShownState.QUEUED || line.state == ShownState.FAILED)) {
            Do(Glyph.AGAIN, S.retry) { act { diablo.engine.retry(waits) } }
            Do(Glyph.TRASH, S.remove) { act { diablo.engine.discard(waits) } }
        }
    }
}

@Composable
fun Do(glyph: Glyph, label: String, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 54.dp).clip(Shape.field).clickable(role = Role.Button, onClick = onClick), horizontalArrangement = Arrangement.spacedBy(18.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(glyph, tint = Tint.sub)
        Say(label, Type.row)
    }
}

@Composable
private fun BoxScope.Viewer(file: Attached, onClose: () -> Unit) {
    val edges = LocalEdges.current
    val seen = rememberPicture(file, 2400)
    var zoom by remember { mutableFloatStateOf(1f) }
    var x by remember { mutableFloatStateOf(0f) }
    var y by remember { mutableFloatStateOf(0f) }
    var gone by remember { mutableFloatStateOf(0f) }
    PredictiveBackHandler { progress ->
        try {
            progress.collect { gone = it.progress }
            onClose()
        } finally {
            gone = 0f
        }
    }
    Box(
        Modifier.matchParentSize().graphicsLayer { alpha = 1f - gone * 0.5f }.background(androidx.compose.ui.graphics.Color.Black).pointerInput(Unit) {
            detectTransformGestures { _, pan, by, _ ->
                zoom = (zoom * by).coerceIn(1f, 6f)
                val w = size.width * (zoom - 1) / 2
                val h = size.height * (zoom - 1) / 2
                x = (x + pan.x).coerceIn(-w, w)
                y = (y + pan.y).coerceIn(-h, h)
            }
        },
        contentAlignment = Alignment.Center,
    ) {
        seen.image?.let {
            Image(it, file.name, Modifier.fillMaxSize().graphicsLayer {
                scaleX = zoom
                scaleY = zoom
                translationX = x
                translationY = y
            }, contentScale = ContentScale.Fit)
        }
        IconButton(Glyph.CLOSE, S.close, Modifier.align(Alignment.TopEnd).padding(top = edges.top + 6.dp, end = edges.right + 6.dp), tint = Tint.text, fill = Tint.raised, onClick = onClose)
    }
}
