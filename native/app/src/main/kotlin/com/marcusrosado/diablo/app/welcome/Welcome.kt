package com.marcusrosado.diablo.app.welcome

import androidx.activity.compose.PredictiveBackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.chat.Bubble
import com.marcusrosado.diablo.app.chat.stripe
import com.marcusrosado.diablo.app.japanese.Pitch
import com.marcusrosado.diablo.app.japanese.WordTile
import com.marcusrosado.diablo.app.meals.Against
import com.marcusrosado.diablo.app.meals.BURNED
import com.marcusrosado.diablo.app.meals.ink
import com.marcusrosado.diablo.app.meals.kcalParts
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.reminders.rememberAlerts
import com.marcusrosado.diablo.app.reminders.rememberReminders
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.Doing
import com.marcusrosado.diablo.core.room.*
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.CancellationException

private enum class Step { CHAT, FOOD, TRAIN, LEARN, PAIR, ALERTS }

@Composable
fun Welcome(first: Boolean, onDone: () -> Unit) {
    var at by rememberSaveable { mutableIntStateOf(0) }
    val step = Step.entries[at]
    val paired = pick { it.device } != null
    val alerts = rememberAlerts()
    val asked = pick { it.pairing.confirm } != null
    LaunchedEffect(asked) { if (asked) at = Step.PAIR.ordinal }
    PredictiveBackHandler(at > 0 || !first) { progress ->
        try {
            progress.collect {}
            if (at > 0) at-- else onDone()
        } catch (e: CancellationException) {
            throw e
        }
    }
    Twin(
        Modifier.background(Tint.bg).clickable(remember { MutableInteractionSource() }, null) {},
        first = {
            val edges = LocalEdges.current
            Box(Modifier.fillMaxSize().background(Tint.surface)) {
                AnimatedContent(step, transitionSpec = {
                    val way = if (targetState > initialState) 1 else -1
                    (slideInHorizontally { it / 5 * way } + fadeIn()) togetherWith (slideOutHorizontally { -it / 5 * way } + fadeOut())
                }, label = "step") {
                    BoxWithConstraints(Modifier.fillMaxSize().padding(start = 20.dp + edges.left, end = 20.dp + edges.right, top = 16.dp + edges.top, bottom = 16.dp + edges.bottom), contentAlignment = Alignment.Center) {
                        val low = this.maxHeight < 330.dp
                        Box(Modifier.widthIn(max = 480.dp)) { Picture(it, low) }
                    }
                }
                if (!first) IconButton(Glyph.CLOSE, S.Welcome.close, Modifier.align(Alignment.TopEnd).padding(top = edges.top + 4.dp, end = edges.right + 4.dp), onClick = onDone)
            }
        },
        second = {
            val edges = LocalEdges.current
            Column(Modifier.fillMaxSize().aboveKeys().background(Tint.bg).padding(start = 24.dp + edges.left, end = 24.dp + edges.right, top = 20.dp + edges.top, bottom = 16.dp), verticalArrangement = Arrangement.spacedBy(18.dp)) {
                Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(18.dp, Alignment.CenterVertically)) {
                    Say(
                        when (step) {
                            Step.CHAT -> S.Welcome.chat
                            Step.FOOD -> S.Welcome.food
                            Step.TRAIN -> S.Welcome.train
                            Step.LEARN -> S.Welcome.learn
                            Step.PAIR -> if (paired) S.Pair.paired else S.Pair.title
                            Step.ALERTS -> if (alerts.on) S.Alerts.ready else S.Alerts.payoff
                        },
                        Type.head,
                    )
                    if (step == Step.ALERTS && !alerts.on) Say(if (alerts.refused) S.Alerts.refused else S.Alerts.cost, Type.row.quiet)
                    if (step == Step.PAIR && !paired) PairForm()
                }
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (s in Step.entries) Box(Modifier.size(if (s == step) 22.dp else 8.dp, 8.dp).clip(CircleShape).background(if (s == step) Tint.text else Tint.hisLine))
                    Spacer(Modifier.weight(1f))
                    when {
                        step < Step.PAIR -> {
                            Chip(S.Welcome.skip) { at = Step.PAIR.ordinal }
                            BigButton(S.Welcome.next) { at++ }
                        }
                        step == Step.PAIR && paired -> BigButton(S.Welcome.next) { at++ }
                        step == Step.ALERTS && alerts.on -> BigButton(S.Welcome.start, onClick = onDone)
                        else -> {
                            Chip(S.Pair.later, onClick = onDone)
                            if (step == Step.ALERTS) BigButton(S.Alerts.turnOn, glyph = Glyph.BELL, onClick = alerts.turnOn)
                        }
                    }
                }
            }
        },
    )
}

private val PLATE = mapOf("protein_g" to 96.0, "carbs_g" to 188.0, "fat_g" to 58.0)
private val WEEK = listOf(2150 to 2480, 2420 to 2390, 1980 to 2610, 2240 to 2450, 2080 to 2700, 2300 to 2520, 1660 to 2150)
private val SETS = mapOf(Group.PUSH to 14, Group.PULL to 11, Group.LEGS to 8, Group.CORE to 5)
private val WORDS = listOf("水" to Shade.GREEN, "ありがとう" to Shade.GREEN, "天気" to Shade.YELLOW, "友達" to Shade.YELLOW, "先生" to Shade.RED, "もちろん" to Shade.GREEN, "散歩" to Shade.NEW)
private val TENKI = listOf(Phrase(listOf(Mora("て", true), Mora("ん", false), Mora("き", false), Mora("が", false)), false), Phrase(listOf(Mora("い", true), Mora("い", false), Mora("で", false), Mora("す", false)), false))

@Composable
private fun Picture(step: Step, short: Boolean) {
    when (step) {
        Step.CHAT -> Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(if (short) 16.dp else 30.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Head(Doing.SPEAKING, "diablo", size = if (short) 72.dp else 132.dp)
            Bubble(Modifier.align(Alignment.End)) { Say(S.Welcome.sampleAsk, Type.chat) }
            Box(Modifier.align(Alignment.Start).stripe(Tint.diablo)) { Say(S.Welcome.sampleReply, Type.chat) }
        }
        Step.FOOD -> Column(verticalArrangement = Arrangement.spacedBy(18.dp)) {
            Against(1660, PLATE, 2150, Side.DEFICIT, null)
            if (!short) Columns(WEEK.mapIndexed { i, (ate, burnt) -> Stack("MTWTFSS"[i].toString(), kcalParts(ate, PLATE.mapValues { it.value * ate / 1660 }), "$ate", line = burnt.toFloat()) }, height = 190.dp, thickest = 30.dp, lineColor = BURNED, chosen = 6, gap = { _, a, b -> sideOf((a - b).toInt()).takeIf { it == Side.DEFICIT }?.ink })
        }
        Step.TRAIN -> BodyMap(SETS, Modifier.fillMaxHeight(0.96f))
        Step.LEARN -> Column(verticalArrangement = Arrangement.spacedBy(if (short) 14.dp else 28.dp)) {
            if (!short) Flow { for ((i, w) in WORDS.withIndex()) WordTile(Word(w.first, emptyList(), w.first, "", (if (w.second == Shade.GREEN) 3 else i % 3), w.second), 3) {} }
            Pitch(TENKI, Tint.yellow)
        }
        Step.PAIR -> Head(Doing.LISTENING, "diablo", size = if (short) 120.dp else 210.dp)
        Step.ALERTS -> {
            val next = rememberReminders(rememberNow(30_000))?.firstOrNull { it.at != null }
            Column(verticalArrangement = Arrangement.spacedBy(if (short) 14.dp else 34.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                if (!short) Fit(next?.local()?.format(DateTimeFormatter.ofPattern("HH:mm")) ?: "18:00", Type.number(84))
                Card(Modifier.fillMaxWidth()) {
                    Row(Modifier.padding(8.dp), horizontalArrangement = Arrangement.spacedBy(22.dp), verticalAlignment = Alignment.CenterVertically) {
                        Head(Doing.SPEAKING, "diablo", size = 40.dp)
                        Column {
                            Say("Diablo", Type.sub.strong.quiet)
                            Say(next?.text ?: S.Alerts.sample, Type.row.strong)
                        }
                    }
                    Flow { for (label in S.Alerts.sampleAnswers) Tag(label, Tint.accent) }
                }
            }
        }
    }
}
