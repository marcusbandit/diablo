package com.marcusrosado.diablo.app.home

import androidx.activity.compose.BackHandler
import androidx.activity.compose.PredictiveBackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.ContentTransform
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.snapshots.SnapshotStateList
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.TalkPane
import com.marcusrosado.diablo.app.chat.rememberAsks
import com.marcusrosado.diablo.app.japanese.Japanese
import com.marcusrosado.diablo.app.meals.Meals
import com.marcusrosado.diablo.app.meals.Scan
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.app.welcome.PairSheet
import com.marcusrosado.diablo.app.welcome.Welcome
import com.marcusrosado.diablo.app.workout.Workout
import com.marcusrosado.diablo.core.chat.doing
import com.marcusrosado.diablo.core.chat.liveLine
import com.marcusrosado.diablo.core.engine.Link
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

enum class Place { JAPANESE, WORKOUT, MEALS, SCAN, SETTINGS }

@Stable
class Nav(first: List<Place> = emptyList()) {
    val stack: SnapshotStateList<Place> = mutableStateListOf(*first.toTypedArray())
    val top: Place? get() = stack.lastOrNull()
    var talking by mutableStateOf(false)

    fun open(place: Place) {
        stack.clear()
        stack.add(place)
    }

    fun push(place: Place) {
        if (top != place) stack.add(place)
    }

    fun back() {
        if (stack.isNotEmpty()) stack.removeAt(stack.lastIndex)
    }

    fun home() = stack.clear()

    companion object {
        val Keeper = listSaver<Nav, String>({ n -> n.stack.map { it.name } }, { names -> Nav(names.map(Place::valueOf)) })
    }
}

val LocalNav = staticCompositionLocalOf { Nav() }
val LocalSplit = compositionLocalOf { false }

@Composable
fun Home(nav: Nav = rememberSaveable(saver = Nav.Keeper) { Nav() }) {
    val choices = LocalDiablo.current.choices
    val welcomed by choices.welcomed
    var again by rememberSaveable { mutableStateOf(false) }
    CompositionLocalProvider(LocalNav provides nav) {
        Box(Modifier.fillMaxSize().background(Tint.bg)) {
            Rooms { again = true }
            if (!welcomed || again) Welcome(first = !welcomed) {
                choices.setWelcomed()
                again = false
            }
        }
    }
}

@Composable
private fun Rooms(onWelcome: () -> Unit) {
    val nav = LocalNav.current
    val scope = rememberCoroutineScope()
    val drawer = rememberDrawerState(DrawerValue.Closed)
    val focus = LocalFocusManager.current
    val shut = { scope.launch { drawer.close() } }
    BoxWithConstraints {
        val fold = LocalFold.current
        val split = maxWidth >= WIDE || (fold.seam == Seam.LEVEL && fold.bent)
        LaunchedEffect(split) { if (split) drawer.snapTo(DrawerValue.Closed) }
        ModalNavigationDrawer(
            drawerContent = {
                Box(Modifier.width(336.dp).fillMaxHeight().background(Tint.surface)) {
                    if (!split) {
                        val bars = WindowInsets.bars
                        val density = androidx.compose.ui.platform.LocalDensity.current
                        val host = remember { SheetHost() }
                        CompositionLocalProvider(LocalEdges provides with(density) { Edges(bars.left.toDp(), bars.top.toDp(), 0.dp, bars.bottom.toDp()) }, LocalSheet provides host) {
                            Overview(shown = drawer.isOpen || drawer.isAnimationRunning) { place ->
                                nav.open(place)
                                shut()
                            }
                            Sheets(host)
                        }
                    }
                }
            },
            drawerState = drawer, gesturesEnabled = !split && (nav.stack.isEmpty() || drawer.isOpen), scrimColor = Tint.scrim,
        ) {
            Shell(
                typingInTalk = nav.talking, covered = nav.stack.isNotEmpty(),
                talk = { apart ->
                    Pane {
                        TalkPane(seeing = apart || nav.stack.isEmpty(), asks = !apart || nav.stack.isNotEmpty(), hint = hintFor(nav.top.takeIf { apart }), where = whereOf(nav.top.takeIf { apart }), onTyping = { nav.talking = it }) {
                            Top(if (apart) null else ({
                                focus.clearFocus()
                                scope.launch { drawer.open() }
                            }), onWelcome)
                        }
                    }
                },
                page = { apart -> CompositionLocalProvider(LocalSplit provides apart) { Page(apart, onWelcome) } },
            )
        }
        BackHandler(drawer.isOpen) { shut() }
    }
}

private fun hintFor(place: Place?) = when (place) {
    Place.JAPANESE -> S.Chat.talkAbout(S.japanese)
    Place.WORKOUT -> S.Chat.talkAbout(S.workout)
    Place.MEALS, Place.SCAN -> S.Chat.talkAbout(S.meals)
    else -> S.Chat.talkTo("Diablo")
}

private fun whereOf(place: Place?) = when (place) {
    Place.JAPANESE -> listOf(S.japanese)
    Place.WORKOUT -> listOf(S.workout)
    Place.MEALS, Place.SCAN -> listOf(S.meals)
    else -> emptyList()
}

@Composable
fun Pane(content: @Composable BoxScope.() -> Unit) {
    val host = remember { SheetHost() }
    CompositionLocalProvider(LocalSheet provides host) {
        Box(Modifier.fillMaxSize()) {
            Box(Modifier.fillMaxSize().then(if (host.shown != null) Modifier.clearAndSetSemantics {} else Modifier), content = content)
            Sheets(host)
        }
    }
}

@Composable
private fun Page(split: Boolean, onWelcome: () -> Unit) {
    val nav = LocalNav.current
    val kept = rememberSaveableStateHolder()
    var gone by remember { mutableFloatStateOf(0f) }
    var depth by remember { mutableIntStateOf(nav.stack.size) }
    val deeper = nav.stack.size >= depth
    SideEffect { depth = nav.stack.size }
    PredictiveBackHandler(nav.stack.isNotEmpty()) { progress ->
        try {
            progress.collect { gone = it.progress }
            nav.back()
        } catch (e: CancellationException) {
            throw e
        } finally {
            gone = 0f
        }
    }
    AnimatedContent(
        nav.top, Modifier.fillMaxSize(),
        transitionSpec = {
            if (deeper) (slideInHorizontally(tween(240, easing = FastOutSlowInEasing)) { it / 8 } + fadeIn(tween(200))) togetherWith ExitTransition.KeepUntilTransitionsFinished
            else ContentTransform(EnterTransition.None, slideOutHorizontally(tween(200)) { it / 8 } + fadeOut(tween(160)), targetContentZIndex = -nav.stack.size - 1f)
        },
        label = "page",
    ) { place ->
        if (place == null && !split) return@AnimatedContent
        Box(Modifier.fillMaxSize().graphicsLayer {
            if (place != null) {
                scaleX = 1f - gone * 0.08f
                scaleY = scaleX
                alpha = 1f - gone * 0.2f
            }
        }.background(if (place == null) Tint.surface else Tint.bg)) {
            kept.SaveableStateProvider(place?.name ?: "overview") {
                Pane {
                    when (place) {
                        null -> Overview(shown = true) { nav.open(it) }
                        Place.JAPANESE -> Japanese(nav::back)
                        Place.WORKOUT -> Workout(nav::back)
                        Place.MEALS -> Meals(nav::back) { nav.push(Place.SCAN) }
                        Place.SCAN -> Scan(nav::back)
                        Place.SETTINGS -> SettingsPage(nav::back, onWelcome)
                    }
                }
            }
        }
    }
}

@Composable
private fun Top(onMenu: (() -> Unit)?, onWelcome: () -> Unit) {
    val engine = LocalDiablo.current.engine
    val edges = LocalEdges.current
    val link = pick { it.link }
    val busy = pick { it.busy }
    val turns = pick { it.turns }
    val mood = pick { doing(it) }
    val asks = rememberAsks()
    val working = busy.isNotEmpty() || turns.isNotEmpty()
    val now = rememberNow(on = working)
    Column(Modifier.padding(top = edges.top)) {
        Row(Modifier.fillMaxWidth().height(60.dp).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            if (onMenu != null) Box {
                IconButton(Glyph.MENU, S.menuOpen, onClick = onMenu)
                if (asks.isNotEmpty()) Box(Modifier.align(Alignment.TopEnd).padding(9.dp).size(9.dp).background(Tint.attention, CircleShape))
            } else Spacer(Modifier.width(10.dp))
            Head(mood, "diablo", Modifier.padding(start = 6.dp), size = 36.dp)
            Column(Modifier.weight(1f).padding(start = 18.dp, end = 10.dp)) {
                Say("Diablo", Type.title.copy(fontSize = 18.sp, lineHeight = 22.sp), lines = 1)
                if (working && link == Link.ONLINE) liveLine(busy, turns, now)?.let { Say(it, Type.small.quiet.tabular, lines = 1) }
            }
        }
        WorkLine(if (working && link == Link.ONLINE) Tint.thinking else null)
        val sheet = LocalSheet.current
        val pair = { sheet.open { close -> PairSheet(close) } }
        val confirm = pick { it.pairing.confirm }
        LaunchedEffect(confirm) { if (confirm != null) pair() }
        when (link) {
            Link.OFFLINE -> Notice(S.Link.offline, S.Link.reconnect, engine::reconnect)
            Link.UNPAIRED -> Notice(S.Link.unpaired, S.Pair.pair, pair)
            Link.REFUSED -> Notice(S.Link.refused, S.Pair.pair, pair)
            else -> Unit
        }
    }
}

@Composable
private fun Notice(text: String, action: String, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 6.dp).clip(Shape.control).background(Tint.attention.copy(alpha = 0.14f)).clickable(role = Role.Button, onClick = onClick).padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Say(text, Type.sub.strong, Modifier.weight(1f))
        Say(action, Type.sub.strong.ink(Tint.attention))
    }
}
