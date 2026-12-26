package com.marcusrosado.diablo.app.chat

import android.content.ClipData
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.toClipEntry
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.asked
import com.marcusrosado.diablo.core.chat.settledLine
import com.marcusrosado.diablo.core.engine.Said
import com.marcusrosado.diablo.core.flag
import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.hub.Question
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import com.marcusrosado.diablo.core.words
import java.net.URLEncoder
import java.time.LocalDate
import java.util.Locale
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

private val DRAWN = setOf("question", "readout", "code", "diff", "table", "list", "places", "git", "artifact", "converter", "image", "flight", "mail", "progress", "stats", "actions", "notice")

fun drawn(blocks: List<JsonObject>): List<JsonObject> = blocks.filter { it.text("kind") in DRAWN }

fun carriesMail(blocks: List<JsonObject>) = blocks.any { it.text("kind") == "mail" && (it.text("from") + it.text("address") + it.text("summary")).isNotEmpty() }

private fun JsonObject.say(key: String) = this[key].words.trim()

@Composable
fun Block(b: JsonObject, section: String, onPicture: (Attached) -> Unit) {
    when (b.text("kind")) {
        "question" -> Asked(b)
        "readout" -> Readout(b.say("title"), b.objects("cells").map { it.say("v") to it.say("k") })
        "stats" -> Readout(b.say("title"), b.objects("items").map { listOf(it.say("value"), it.say("unit")).filter(String::isNotEmpty).joinToString(" ") to it.say("label") })
        "converter" -> Readout(b.say("title"), listOf(b.say("rate") to "${b.say("a")} to ${b.say("b")}"))
        "code" -> Code(b.text("code"))
        "diff" -> Diff(b)
        "table" -> Titled(b.say("title")) { Grid(b["head"].list.map { AnnotatedString(it.words) }, b["rows"].list.map { r -> r.list.map { AnnotatedString(it.words) } }) }
        "list" -> Listed(b.say("title"), b.objects("items").map { Entry(it.say("title"), it.say("detail"), it.say("trailing"), it.say("url")) })
        "git" -> Listed(b.say("title"), b.objects("commits").map { Entry(it.say("text"), it.say("kind"), it.say("rtime"), "") })
        "artifact" -> Listed(listOf(b.say("title"), b.say("version")).filter(String::isNotEmpty).joinToString(" "), b.texts("facts").map { Entry(it, "", "", "") })
        "places" -> Places(b)
        "image" -> Pictured(b, onPicture)
        "flight" -> Flights(b, section)
        "mail" -> Mail(b)
        "progress" -> Progress(b)
        "actions" -> Actions(b, section)
        "notice" -> Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            if (b.say("title").isNotEmpty()) Say(b.say("title"), Type.small.strong.quiet)
            Say(b.say("text"), Type.sub.ink(if (b.text("tone") == "fail") Tint.trouble else Tint.sub))
        }
    }
}

@Composable
private fun Titled(title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (title.isNotEmpty()) Say(title, Type.body.strong)
        content()
    }
}

@Composable
private fun Asked(b: JsonObject) {
    val q = remember(b) { Question(b) }
    Box(Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised).padding(16.dp)) {
        if (q.pending) AskRow(asked(q))
        else Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Say(q.question, Type.body.quiet)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (q.state == "answered") Icon(Glyph.CHECK, tint = Tint.speaking, size = 16.dp, weight = 2.6f)
                Say(settledLine(q), Type.sub.strong)
            }
        }
    }
}

@Composable
private fun Readout(title: String, cells: List<Pair<String, String>>) = Titled(title) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        for ((value, label) in cells) Column {
            Say(value, Type.title)
            Say(label, Type.small.quiet)
        }
    }
}

@Composable
private fun Diff(b: JsonObject) = Titled(b.say("title")) {
    Column(Modifier.fillMaxWidth().clip(Shape.field).background(Tint.raised).horizontalScroll(rememberScrollState()).padding(vertical = 10.dp)) {
        for (l in b.text("diff").split("\n")) {
            val ink = if (l.startsWith("+")) Tint.speaking else if (l.startsWith("-")) Tint.trouble else Tint.sub
            Text(l.ifEmpty { " " }, Modifier.padding(horizontal = 14.dp), style = Type.small.copy(fontFamily = FontFamily.Monospace, color = ink), softWrap = false)
        }
    }
}

private data class Entry(val title: String, val detail: String, val trailing: String, val url: String)

@Composable
private fun Listed(title: String, items: List<Entry>) = Titled(title) {
    val context = LocalContext.current
    Column {
        items.forEachIndexed { i, it ->
            if (i > 0) Box(Modifier.fillMaxWidth().height(1.dp).background(Tint.line))
            val open = it.url.startsWith("https://") || it.url.startsWith("http://")
            Row(Modifier.fillMaxWidth().clickable(enabled = open) { openLink(context, it.url) }.padding(vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Say(it.title, Type.body.strong)
                    if (it.detail.isNotEmpty()) Say(it.detail, Type.sub.quiet)
                }
                if (it.trailing.isNotEmpty()) Say(it.trailing, Type.sub.quiet.tabular)
                if (open) Icon(Glyph.CHEVRON, tint = Tint.dim, size = 16.dp)
            }
        }
    }
}

@Composable
private fun Places(b: JsonObject) {
    val context = LocalContext.current
    Titled(b.say("title")) {
        Column {
            b.objects("places").filter { it.say("name").isNotEmpty() }.take(12).forEachIndexed { i, p ->
                if (i > 0) Box(Modifier.fillMaxWidth().height(1.dp).background(Tint.line))
                val walk = p.whole("walk_min")
                val far = p.number("distance_m")
                val how = when {
                    walk != null && walk <= 40 -> S.Places.walk(walk)
                    far != null -> S.Places.km(String.format(Locale.ROOT, "%.1f", far / 1000))
                    else -> ""
                }
                val maps = p.say("maps_url").takeIf { it.startsWith("https://") } ?: "https://www.google.com/maps/search/?api=1&query=${URLEncoder.encode("${p.say("name")} ${p.say("address")}".trim(), "UTF-8")}"
                Row(Modifier.fillMaxWidth().clickable(onClickLabel = S.Places.open) { openLink(context, maps) }.padding(vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Box(Modifier.size(28.dp).background(Tint.attention, CircleShape), contentAlignment = Alignment.Center) { Say("${i + 1}", Type.sub.strong.ink(Tint.attentionInk)) }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Say(p.say("name"), Type.body.strong)
                        val facts = listOf(p.say("kind_label"), p.say("price"), p.say("hours")).filter(String::isNotEmpty).joinToString(" · ")
                        if (facts.isNotEmpty()) Say(facts, Type.sub.quiet)
                        if (p.say("address").isNotEmpty()) Say(p.say("address"), Type.sub.dim)
                        if (p.say("note").isNotEmpty()) Say(p.say("note"), Type.sub.quiet)
                    }
                    if (how.isNotEmpty()) Say(how, Type.sub.strong.tabular)
                }
            }
        }
    }
}

@Composable
private fun Pictured(b: JsonObject, onPicture: (Attached) -> Unit) {
    val id = b.say("file")
    if (id.isEmpty()) return
    val file = remember(id) { Attached(id, b.say("caption").ifEmpty { b.say("title") }, 0, "image/*") }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Picture(file, Modifier.fillMaxWidth(), onPicture)
        if (b.say("caption").isNotEmpty()) Say(b.say("caption"), Type.sub.quiet)
    }
}

@Composable
fun Picture(file: Attached, modifier: Modifier, onPicture: (Attached) -> Unit) {
    val seen = rememberPicture(file)
    val image = seen.image
    if (image != null) Image(image, file.name, modifier.heightIn(max = 420.dp).clip(Shape.field).clickable(role = Role.Image) { onPicture(file) }, contentScale = ContentScale.Fit, alignment = Alignment.TopStart)
    else Box(modifier.aspectRatio(4f / 3).clip(Shape.field).background(Tint.raised), contentAlignment = Alignment.Center) { if (seen.done) Icon(Glyph.PICTURE, tint = Tint.dim) }
}

private fun day(raw: String): String = runCatching { LocalDate.parse(raw) }.getOrNull()?.let {
    val week = it.dayOfWeek.name.take(3).lowercase().replaceFirstChar(Char::uppercase)
    val month = it.month.name.take(3).lowercase().replaceFirstChar(Char::uppercase)
    "$week ${it.dayOfMonth} $month"
} ?: raw

@Composable
fun Tag(text: String, ink: Color, modifier: Modifier = Modifier) {
    Say(text, Type.small.strong.ink(ink), modifier.clip(CircleShape).background(ink.copy(alpha = 0.16f)).padding(horizontal = 10.dp, vertical = 4.dp), lines = 1)
}

private fun statusInk(s: String) = when (s) {
    "cancelled" -> Tint.trouble
    "delayed", "changed" -> Tint.attention
    else -> Tint.speaking
}

@Composable
private fun Flights(b: JsonObject, section: String) {
    val engine = LocalDiablo.current.engine
    val context = LocalContext.current
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        val title = b.say("title").ifEmpty { b.say("airline") }
        if (title.isNotEmpty()) Say(title, Type.body.strong)
        for (leg in b.objects("legs")) Column(Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            val from = leg.obj("from")
            val to = leg.obj("to")
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Say(listOf(leg.say("flight"), day(leg.say("date"))).filter(String::isNotEmpty).joinToString(" · "), Type.sub.quiet)
                S.Flight.status[leg.say("status")]?.let { Tag(it, statusInk(leg.say("status"))) }
            }
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                End(from, leg.say("depart"), leg.say("was_depart"), Alignment.Start)
                Column(Modifier.weight(1f).padding(horizontal = 14.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Box(Modifier.fillMaxWidth().height(2.dp).background(Tint.hisLine, CircleShape))
                    if (leg.say("duration").isNotEmpty()) Say(leg.say("duration"), Type.small.dim)
                }
                End(to, leg.say("arrive"), leg.say("was_arrive"), Alignment.End)
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                for ((label, value) in listOf(S.Flight.terminal to from?.say("terminal"), S.Flight.gate to from?.say("gate"), S.Flight.seat to leg.say("seat"), S.Flight.booking to b.say("booking"))) {
                    if (!value.isNullOrEmpty()) Column {
                        Say(label, Type.small.dim)
                        Say(value, Type.body.strong)
                    }
                }
            }
        }
        for (n in b.objects("notices")) Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Say(n.say("title"), Type.body.strong.ink(if (n.text("tone") == "fail") Tint.trouble else Tint.attention))
            if (n.say("text").isNotEmpty()) Say(n.say("text"), Type.sub.quiet)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (o in n.objects("options")) if (o.say("label").isNotEmpty()) Chip(o.say("label")) { if (o.say("url").startsWith("https://")) openLink(context, o.say("url")) else if (o.say("say").isNotEmpty()) engine.send(o.say("say"), section) }
            }
        }
    }
}

@Composable
private fun End(at: JsonObject?, time: String, was: String, side: Alignment.Horizontal) {
    Column(horizontalAlignment = side) {
        Say(at?.say("code").orEmpty().uppercase(), Type.head)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (was.isNotEmpty() && was != time) Say(was, Type.sub.dim.copy(textDecoration = androidx.compose.ui.text.style.TextDecoration.LineThrough))
            Say(time, Type.body.strong.tabular)
        }
        val city = at?.say("city").orEmpty()
        if (city.isNotEmpty()) Say(city, Type.small.quiet.copy(textAlign = if (side == Alignment.End) TextAlign.End else TextAlign.Start))
    }
}

@Composable
private fun Mail(b: JsonObject) {
    val context = LocalContext.current
    Column(Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised).padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (b.flag("unread")) Box(Modifier.size(9.dp).background(Tint.listening, CircleShape))
            Say(b.say("from").ifEmpty { b.say("address") }, Type.row.strong, Modifier.weight(1f), lines = 1)
        }
        if (b.say("subject").isNotEmpty() && b.say("subject") != b.say("summary")) Say(b.say("subject"), Type.sub.quiet)
        if (b.say("summary").isNotEmpty()) Say(b.say("summary"), Type.body)
        if (b.say("code").isNotEmpty()) Row(verticalAlignment = Alignment.CenterVertically) {
            Text(b.say("code"), Modifier.weight(1f), style = Type.head.copy(fontFamily = FontFamily.Monospace, letterSpacing = 4.sp))
            val clip = LocalClipboard.current
            val scope = rememberCoroutineScope()
            Chip(S.Chat.copy) { scope.launch { clip.setClipEntry(ClipData.newPlainText("Diablo", b.say("code")).toClipEntry()) } }
        }
        val due = b.say("due_words")
        if (due.isNotEmpty() || b.say("note").isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (due.isNotEmpty()) Tag(if (b.text("due_state") == "past") S.Mail.past(due) else S.Mail.due(due), if (b.text("due_state") == "past") Tint.trouble else Tint.attention)
            if (b.say("note").isNotEmpty()) Tag(b.say("note"), Tint.sub)
        }
        if (b.say("url").startsWith("https://")) Chip(S.Mail.open) { openLink(context, b.say("url")) }
    }
}

@Composable
private fun Progress(b: JsonObject) {
    val value = b.number("value") ?: 0.0
    val max = b.number("max") ?: 0.0
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Say(b.say("label"), Type.body.strong, Modifier.weight(1f))
            Say("${b["value"].words} / ${b["max"].words}", Type.sub.quiet.tabular)
        }
        Box(Modifier.fillMaxWidth().height(8.dp).clip(CircleShape).background(Tint.press)) {
            Box(Modifier.fillMaxHeight().fillMaxWidth(if (max > 0) (value / max).coerceIn(0.0, 1.0).toFloat() else 0f).background(Tint.speaking, CircleShape))
        }
        if (b.say("caption").isNotEmpty()) Say(b.say("caption"), Type.small.quiet)
    }
}

@Composable
private fun Actions(b: JsonObject, section: String) {
    val engine = LocalDiablo.current.engine
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var said by remember { mutableStateOf<Pair<String, Boolean>?>(null) }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (it in b.objects("items")) Chip(it.say("label"), enabled = !busy) {
                val act = it.obj("act")
                if (act != null) {
                    busy = true
                    scope.launch {
                        said = when (val out = engine.act(act, section)) {
                            is Said.Ok -> out.value.message.ifEmpty { null }?.let { m -> m to false }
                            is Said.No -> out.why to true
                        }
                        busy = false
                    }
                } else if (it.say("say").isNotEmpty() && it["send"].flag != false) engine.send(it.say("say"), section)
            }
        }
        said?.let { (text, failed) -> Say(text, Type.sub.ink(if (failed) Tint.trouble else Tint.sub)) }
    }
}
