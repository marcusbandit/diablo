package com.marcusrosado.diablo.app.meals

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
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
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.rememberPicture
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.room.*
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

val Macro.ink: Color
    get() = when (this) {
        Macro.PROTEIN -> Tint.push
        Macro.CARBS -> Tint.legs
        Macro.FAT -> Tint.core
    }
val UNKNOWN = Color(0xFF8A9099)
val BURNED = Color(0xFFD5D8DC)

val Side.ink: Color
    get() = when (this) {
        Side.DEFICIT -> Tint.deficit
        Side.SURPLUS -> Tint.surplus
        Side.EVEN -> Tint.sub
    }
val Side.label: String
    get() = when (this) {
        Side.DEFICIT -> S.Food.deficit
        Side.SURPLUS -> S.Food.surplus
        Side.EVEN -> S.Food.even
    }

private val CLOCK = DateTimeFormatter.ofPattern("HH:mm")
private fun local(ts: Double): LocalDateTime = LocalDateTime.ofInstant(Instant.ofEpochSecond(ts.toLong()), ZoneId.systemDefault())
fun clock(ts: Double): String = local(ts).format(CLOCK)

fun kcalParts(kcal: Int?, n: Amounts): List<Pair<Color, Float>> = if (kcal == null || kcal <= 0) emptyList() else sharesOf(kcal, n).map { (m, v) -> (m?.ink ?: UNKNOWN) to v.toFloat() }

@Composable
fun rememberMeals(day: LocalDate, until: LocalDate): MealLog? {
    val since = until.minusDays(6)
    val raw = room("meals:$until:$day", "/v1/meals/days?since=$since&until=$until&detail=$day", "meals").data
    val read = remember(raw) { readMealLog(raw) }
    var last by remember { mutableStateOf(read) }
    LaunchedEffect(read) { if (read != null) last = read }
    return read ?: last
}

@Composable
fun Meals(onBack: () -> Unit, onScan: () -> Unit) {
    val today = dayAt(MEAL_ROLL)
    var back by rememberSaveable { mutableIntStateOf(0) }
    var weeks by rememberSaveable { mutableIntStateOf(0) }
    val day = today.minusDays(back.toLong())
    val until = today.minusWeeks(weeks.toLong())
    val log = rememberMeals(day, until)
    val sheet = LocalSheet.current
    val kitchen = LocalDiablo.current.kitchen
    val plate = kitchen.plate
    LaunchedEffect(plate) {
        if (plate != null) {
            kitchen.taken()
            sheet.open { close -> PlateSheet(plate, close) }
        }
    }
    val go = { by: Int ->
        val to = (weeks + by).coerceAtLeast(0)
        weeks = to
        back = to * 7
    }
    RoomPage(
        S.meals, onBack,
        actions = {
            IconButton(Glyph.CHEVRON_LEFT, S.Food.earlier, enabled = log?.first?.isBefore(until.minusDays(6)) == true, tint = if (log?.first?.isBefore(until.minusDays(6)) == true) Tint.text else Tint.hisLine) { go(1) }
            IconButton(Glyph.CHEVRON, S.Food.later, enabled = weeks > 0, tint = if (weeks > 0) Tint.text else Tint.hisLine) { go(-1) }
        },
        foot = { Logger(onScan) },
        first = {
            if (log == null) Waits() else {
                Hero(log, day, until) { back = (today.toEpochDay() - it.toEpochDay()).toInt() }
                if (log.detail == day && log.meals.isNotEmpty()) Eaten(log, day) { meal -> sheet.open { close -> MealSheet(meal, close) } }
            }
        },
        second = {
            log?.on(day)?.takeIf { it.known }?.let { Nutrients(it, log, day == log.today) }
            log?.pace?.let { PaceCard(it) }
        },
    )
}

@Composable
private fun Hero(log: MealLog, day: LocalDate, until: LocalDate, onPick: (LocalDate) -> Unit) {
    val days = daysFrom(until.minusDays(6), until)
    val on = log.on(day)
    Card(Modifier.fillMaxWidth(), gap = 18.dp) {
        val running = day == log.today
        val burned = on?.burned
        val gap = if (on?.known == true && burned != null) on.kcal!! - burned.kcal else null
        val side = gap?.let(::sideOf)
        val judged = running || on?.whole == true
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Say(dayTitle(day, log.today), Type.sub.strong.quiet)
                when {
                    gap != null && side != null && judged -> Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Fit(thousands(abs(gap)), Type.number(52).ink(if (side == Side.EVEN) Tint.text else side.ink), Modifier.weight(1f, fill = false))
                        Say(if (running) S.Food.soFar(side.label) else side.label, Type.sub.strong, Modifier.padding(bottom = 10.dp))
                    }
                    else -> Say(if (on?.known != true) S.Food.nothing else if (on.state != "whole") S.Food.incomplete else S.Food.burnedPart, Type.head, Modifier.padding(vertical = 9.dp))
                }
            }
        }
        if (days.none { log.on(it)?.let { d -> d.known || d.burned != null } == true }) return@Card
        Against(on?.kcal.takeIf { on?.known == true }, on?.nutrients.orEmpty(), burned?.kcal, side.takeIf { judged }, burned?.takeIf { running || it.state != "whole" }?.let { clock(it.until) }, faint = !judged)
        val shown = days.map { d ->
            val m = log.on(d)
            val eaten = m?.kcal?.takeIf { m.known }
            val both = eaten != null && m?.burned != null
            Stack(
                letterOf(d), kcalParts(eaten, m?.nutrients.orEmpty()),
                "${dayTitle(d, log.today)}, " + (eaten?.let { "${S.Food.eaten} $it" } ?: S.Food.nothing) + (m?.burned?.let { ", ${S.Food.burned} ${it.kcal}" } ?: ""),
                line = m?.burned?.kcal?.toFloat(), missing = eaten == null && d <= log.today, faint = !both || (d != log.today && m?.whole != true),
            )
        }
        Columns(shown, chosen = days.indexOf(day).takeIf { it >= 0 }, lineColor = BURNED, height = 190.dp, thickest = 30.dp, gap = { c, eaten, burned -> if (c.faint) null else sideOf((eaten - burned).roundToInt()).takeIf { it == Side.DEFICIT }?.ink }) { onPick(days[it]) }
        Legend(Macro.entries.map { Key(S.Food.nutrients.getValue(it.key), it.ink) } + Key(S.Food.burned, BURNED))
    }
}

@Composable
fun Against(eaten: Int?, n: Amounts, burned: Int?, side: Side?, until: String?, faint: Boolean = false, tall: Dp = 26.dp) {
    val top = maxOf(eaten ?: 0, burned ?: 0, 1).toFloat()
    val grow = grown()
    val ate = eased((eaten ?: 0) / top) * grow
    val burnt = eased((burned ?: 0) / top) * grow
    val parts = kcalParts(eaten, n)
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Line(Glyph.CUTLERY, S.Food.eaten, eaten) {
            Box(Modifier.fillMaxWidth().height(tall).drawBehind {
                val wide = size.width * ate
                val air = 2.dp.toPx()
                val sum = parts.sumOf { it.second.toDouble() }.toFloat().coerceAtLeast(1f)
                var x = 0f
                parts.forEachIndexed { i, (color, v) ->
                    val w = wide * v / sum
                    pill(if (faint) color.copy(alpha = 0.55f) else color, x, 0f, w - if (i == parts.lastIndex) 0f else air, size.height, if (i == 0) 6.dp.toPx() else 0f, if (i == parts.lastIndex) 6.dp.toPx() else 0f, level = true)
                    x += w
                }
                if (side == Side.DEFICIT && burnt > ate) dashed(Tint.deficit, wide + 3.dp.toPx(), size.width * burnt - wide - 4.dp.toPx())
            })
        }
        Line(Glyph.FLAME, listOfNotNull(S.Food.burned, until?.let(S.Food::until)).joinToString(" "), burned) {
            Box(Modifier.fillMaxWidth().height(tall).drawBehind {
                pill(if (faint) BURNED.copy(alpha = 0.55f) else BURNED, 0f, 0f, size.width * burnt, size.height, 6.dp.toPx(), 6.dp.toPx(), level = true)
                if (side == Side.SURPLUS && ate > burnt) dashed(Tint.surplus, size.width * burnt + 3.dp.toPx(), size.width * (ate - burnt) - 4.dp.toPx())
            })
        }
    }
}

private fun androidx.compose.ui.graphics.drawscope.DrawScope.dashed(color: Color, x: Float, width: Float) {
    if (width < 6.dp.toPx()) return
    val t = 1.5.dp.toPx()
    drawRoundRect(color.copy(alpha = 0.16f), Offset(x, 0f), Size(width, size.height), CornerRadius(6.dp.toPx()))
    drawRoundRect(color, Offset(x + t / 2, t / 2), Size(width - t, size.height - t), CornerRadius(6.dp.toPx()), Stroke(t, pathEffect = PathEffect.dashPathEffect(floatArrayOf(5.dp.toPx(), 4.dp.toPx()))))
}

@Composable
private fun Line(glyph: Glyph, label: String, kcal: Int?, bar: @Composable () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            Icon(glyph, tint = Tint.sub, size = 16.dp)
            Say(label, Type.sub.quiet, Modifier.weight(1f), lines = 1)
            Say(kcal?.let { "${thousands(it)} kcal" } ?: "-", Type.sub.strong.tabular)
        }
        bar()
    }
}

@Composable
private fun Eaten(log: MealLog, day: LocalDate, onOpen: (Meal) -> Unit) {
    val most = log.meals.maxOf { it.kcal ?: 0 }.coerceAtLeast(1)
    Card(Modifier.fillMaxWidth(), pad = 0.dp, gap = 0.dp) {
        Clock(log.meals, day, Modifier.padding(start = 16.dp, end = 16.dp, top = 16.dp, bottom = 6.dp))
        for (meal in log.meals) Row(
            Modifier.fillMaxWidth().clickable(role = Role.Button) { onOpen(meal) }.padding(horizontal = 16.dp, vertical = 11.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically,
        ) {
            Say(clock(meal.ts), Type.sub.quiet.tabular, Modifier.width(40.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Say(meal.what.ifEmpty { meal.items.joinToString { it.name } }, Type.body.strong, Modifier.weight(1f), lines = 1)
                    Say(meal.kcal?.let { thousands(it) } ?: "-", Type.body.strong.tabular)
                }
                Shares(meal.kcal, meal.nutrients, (meal.kcal ?: 0) / most.toFloat(), 10.dp)
                if (meal.twin) Say(S.Food.twin, Type.small.strong.ink(Tint.attention))
            }
            meal.photo?.let { Thumb(it, 44.dp) }
        }
        Spacer(Modifier.height(6.dp))
    }
}

@Composable
fun Thumb(photo: String, size: Dp) {
    val seen = rememberPicture(Attached(id = photo, name = "photo.jpg", mediaType = "image/jpeg"), 320)
    seen.image?.let { Image(it, null, Modifier.size(size).clip(Shape.field), contentScale = ContentScale.Crop) }
}

@Composable
fun Shares(kcal: Int?, n: Amounts, part: Float, tall: Dp, modifier: Modifier = Modifier) {
    val to = eased(part.coerceIn(0f, 1f)) * grown()
    val parts = kcalParts(kcal, n)
    Box(modifier.fillMaxWidth().height(tall).drawBehind {
        val sum = parts.sumOf { it.second.toDouble() }.toFloat().coerceAtLeast(1f)
        var x = 0f
        parts.forEachIndexed { i, (color, v) ->
            val w = size.width * to * v / sum
            pill(color, x, 0f, w - if (i == parts.lastIndex) 0f else 2.dp.toPx(), size.height, if (i == 0) 4.dp.toPx() else 0f, if (i == parts.lastIndex) 4.dp.toPx() else 0f, level = true)
            x += w
        }
    })
}

@Composable
private fun Clock(meals: List<Meal>, day: LocalDate, modifier: Modifier) {
    val m = rememberTextMeasurer()
    val grow = grown(day)
    val start = remember(day) { day.atTime(MEAL_ROLL, 0).atZone(ZoneId.systemDefault()).toEpochSecond() }
    val most = meals.maxOf { it.kcal ?: 0 }.coerceAtLeast(400).toFloat()
    val now = rememberNow(60_000)
    Canvas(modifier.fillMaxWidth().height(96.dp).semantics { contentDescription = meals.joinToString { "${clock(it.ts)} ${it.kcal ?: ""}" } }) {
        val mid = 38.dp.toPx()
        val side = 14.dp.toPx()
        val wide = size.width - side * 2
        fun x(ts: Double) = side + ((ts - start) / 86_400.0).coerceIn(0.0, 1.0).toFloat() * wide
        drawLine(Tint.hisLine, Offset(side, mid), Offset(side + wide, mid), 2.dp.toPx(), StrokeCap.Round)
        for (h in listOf(6, 12, 18, 24)) {
            val at = side + (h - MEAL_ROLL) / 24f * wide
            drawLine(Tint.hisLine, Offset(at, mid - 4.dp.toPx()), Offset(at, mid + 4.dp.toPx()), 2.dp.toPx(), StrokeCap.Round)
            words(m, "%02d".format(h % 24), Type.small.dim.tabular, at, size.height, 0.5f, 1f)
        }
        if (now > start && now < start + 86_400) drawLine(Tint.text, Offset(x(now), 4.dp.toPx()), Offset(x(now), size.height - 20.dp.toPx()), 1.5.dp.toPx(), StrokeCap.Round)
        for (meal in meals.sortedByDescending { it.kcal ?: 0 }) {
            val r = (8 + 26 * sqrt((meal.kcal ?: 0) / most)) * density * grow
            val c = Offset(x(meal.ts), mid)
            drawCircle(Tint.raised, r + 2.dp.toPx(), c)
            val parts = kcalParts(meal.kcal, meal.nutrients)
            val sum = parts.sumOf { it.second.toDouble() }.toFloat()
            if (sum <= 0f) drawCircle(UNKNOWN, r, c, style = Stroke(2.dp.toPx()))
            var at = -90f
            for ((color, v) in parts) {
                val turn = 360f * v / sum
                drawArc(color, at, turn, true, Offset(c.x - r, c.y - r), Size(r * 2, r * 2))
                at += turn
            }
        }
    }
}

private fun amount(key: String, v: Double): String = if (key.endsWith("_mg")) thousands(v.roundToInt()) else if (v < 10) plainNumber(v) else thousands(v.roundToInt())
private fun unitOf(key: String) = if (key.endsWith("_mg")) "mg" else "g"

@Composable
private fun Nutrients(day: MealDay, log: MealLog, running: Boolean) {
    val energy = energyOf(day.nutrients)
    val sum = energy.values.sum().coerceAtLeast(1.0)
    Card(Modifier.fillMaxWidth(), gap = 18.dp) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            for (macro in Macro.entries) {
                val value = day.nutrients[macro.key]
                val goal = log.goal(macro.key)?.takeIf { macro == Macro.PROTEIN && it.low != null }
                val share = (energy.getValue(macro) / sum).toFloat()
                Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(7.dp)) {
                    Ring(goal?.let { ((value ?: 0.0) / it.low!!).toFloat() } ?: share, macro.ink, size = 88.dp, thick = 10.dp) {
                        Row(verticalAlignment = Alignment.Bottom) {
                            Say(value?.let { amount(macro.key, it) } ?: "-", Type.number(24))
                            Say("g", Type.small.quiet, Modifier.padding(start = 2.dp, bottom = 3.dp))
                        }
                    }
                    Say(S.Food.nutrients.getValue(macro.key), Type.sub.strong)
                    Say(goal?.let { S.Food.atLeast("${it.low!!.roundToInt()} g") } ?: S.Food.of((share * 100).roundToInt()), Type.small.quiet)
                }
            }
        }
        Column(verticalArrangement = Arrangement.spacedBy(13.dp)) {
            for (key in MINOR) {
                val value = day.nutrients[key] ?: continue
                val goal = log.goal(key) ?: continue
                Aim(key, value, goal, running)
            }
        }
    }
}

@Composable
private fun Aim(key: String, value: Double, goal: Goal, running: Boolean) {
    val reach = reachOf(goal, value, running)
    val part = eased(reach.part) * grown()
    val ink = if (reach.over) Tint.surplus else if (reach.met) Tint.speaking else Tint.listening
    val top = if (goal.kind == "floor") goal.low else goal.high
    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            Say(S.Food.nutrients[key] ?: key, Type.sub.strong, Modifier.weight(1f), lines = 1)
            Say(amount(key, value), Type.sub.strong.tabular)
            top?.let { Say(if (goal.kind == "floor") S.Food.atLeast("${amount(key, it)} ${unitOf(key)}") else S.Food.atMost("${amount(key, it)} ${unitOf(key)}"), Type.small.dim.tabular) }
        }
        Box(Modifier.fillMaxWidth().height(14.dp).drawBehind {
            val h = 8.dp.toPx()
            val y = (size.height - h) / 2
            pill(Tint.press, 0f, y, size.width, h, h / 2, h / 2, level = true)
            pill(ink, 0f, y, size.width * part, h, h / 2, h / 2, level = true)
            val at = (size.width * reach.aim).coerceIn(1.5.dp.toPx(), size.width - 1.5.dp.toPx())
            drawLine(Tint.raised, Offset(at, 0f), Offset(at, size.height), 6.dp.toPx())
            drawLine(Tint.text, Offset(at, 0f), Offset(at, size.height), 2.5.dp.toPx(), StrokeCap.Round)
        })
    }
}

@Composable
private fun PaceCard(pace: Pace) {
    val side = sideOf(pace.balance)
    val steady = abs(pace.kgWeek) < 0.05
    val ink = if (steady) Tint.sub else side.ink
    val at = (pace.kgWeek / 1.0).coerceIn(-1.0, 1.0).toFloat() * grown()
    val m = rememberTextMeasurer()
    Titled(S.Food.pace) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(18.dp), verticalAlignment = Alignment.CenterVertically) {
            Canvas(Modifier.width(150.dp).height(96.dp)) {
                val t = 13.dp.toPx()
                val r = 66.dp.toPx()
                val c = Offset(size.width / 2, r + t / 2)
                val box = Size(r * 2, r * 2)
                val from = Offset(c.x - r, c.y - r)
                drawArc(Tint.press, 180f, 180f, false, from, box, style = Stroke(t, cap = StrokeCap.Round))
                if (abs(at) > 0.01f) drawArc(ink, 270f, 90f * at, false, from, box, style = Stroke(t, cap = StrokeCap.Round))
                val turn = Math.toRadians((270 + 90 * at).toDouble())
                val tip = Offset(c.x + (r - t) * cos(turn).toFloat(), c.y + (r - t) * sin(turn).toFloat())
                drawLine(Tint.text, c, tip, 3.dp.toPx(), StrokeCap.Round)
                drawCircle(Tint.text, 5.dp.toPx(), c)
                words(m, "-1 kg", Type.small.dim, c.x - r, size.height, 0.4f, 1f)
                words(m, "+1 kg", Type.small.dim, c.x + r, size.height, 0.6f, 1f)
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                if (steady) Say(S.Food.steady, Type.title) else {
                    Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                        Fit(plainNumber(abs(pace.kgWeek)), Type.number(40).ink(ink))
                        Say("kg", Type.sub.strong, Modifier.padding(bottom = 7.dp))
                    }
                    Say(if (pace.kgWeek < 0) S.Food.lost else S.Food.gained, Type.sub.strong)
                }
                Say(S.Food.rests("${thousands(abs(pace.balance))} kcal ${side.label.lowercase()}", pace.days), Type.small.quiet)
            }
        }
    }
}
