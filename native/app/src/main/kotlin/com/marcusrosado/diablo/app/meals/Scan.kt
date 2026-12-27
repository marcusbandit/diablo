package com.marcusrosado.diablo.app.meals

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.Rooms
import com.marcusrosado.diablo.app.chat.Field
import com.marcusrosado.diablo.app.chat.rememberPicture
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.engine.Said
import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.room.*
import java.io.File
import java.util.UUID
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

private const val LABEL_MS = 120_000L

sealed interface Step {
    data object Look : Step
    data class Amount(val product: Product, val loggedAt: Double?, val amount: String, val unit: String, val key: String) : Step
    data class Stuck(val why: String, val code: String?, val text: String, val kind: String) : Step
    data class Label(val draft: Draft, val shot: File?) : Step
}

private fun amountOf(p: Product, loggedAt: Double?): Step.Amount {
    val unit = p.units.firstOrNull() ?: p.basis
    return Step.Amount(p, loggedAt, startAmount(p, unit), unit, "product-${UUID.randomUUID()}")
}

class Scanning(private val engine: Engine, private val rooms: Rooms, private val scope: CoroutineScope, private val onLogged: () -> Unit) {
    enum class Work { FINDING, READING, SAVING }

    val steps = mutableStateListOf<Step>(Step.Look)
    val step: Step get() = steps.last()
    var work by mutableStateOf<Work?>(null)
        private set
    var note by mutableStateOf<String?>(null)
    private val gate = Gate()
    private var job: Job? = null

    private fun now() = System.currentTimeMillis()

    private fun go(what: Work, block: suspend () -> Unit) {
        job?.cancel()
        work = what
        note = null
        job = scope.launch {
            block()
            work = null
            if (step == Step.Look) gate.open(now())
        }
    }

    fun replace(next: Step) {
        steps[steps.lastIndex] = next
    }

    fun undo(): Boolean {
        if (work == Work.FINDING || work == Work.READING) {
            job?.cancel()
            work = null
            gate.open(now())
            return true
        }
        if (steps.size == 1) return false
        steps.removeAt(steps.lastIndex)
        note = null
        gate.open(now())
        return true
    }

    fun seen(text: String, kind: String) {
        if (step == Step.Look && work == null && gate.take(text, now())) find(text, kind)
    }

    fun find(text: String, kind: String, over: Boolean = false) = go(Work.FINDING) { look(text, kind, over) }

    private suspend fun look(text: String, kind: String, over: Boolean) {
        val show = { next: Step -> if (over) replace(next) else steps.add(next).let { } }
        when (val said = engine.tell { it.send("POST", "/v1/products/scan", jsonOf("text" to text, "kind" to kind), 30_000) }) {
            is Said.No -> note = S.offline
            is Said.Ok -> when (val got = readScan(said.value)) {
                null -> note = S.Pack.failed
                is Scanned.Found -> show(amountOf(got.product, got.loggedAt))
                is Scanned.Trouble -> if (got.why == "no_code" || got.why == "wrong_code") note = S.Pack.trouble[if (kind.isEmpty()) "wrong_code" else got.why] else show(Step.Stuck(got.why, got.code, text, kind))
            }
        }
    }

    fun read(photo: File) {
        val on = (step as? Step.Amount)?.product
        val code = on?.code ?: (step as? Step.Stuck)?.code
        go(Work.READING) {
            val up = engine.tell { it.upload("label.jpg", "image/jpeg", photo) }
            if (up !is Said.Ok) {
                note = S.offline
                return@go
            }
            when (val said = engine.tell { it.send("POST", "/v1/products/label", jsonOf("file" to up.value.id, "code" to code), LABEL_MS) }) {
                is Said.Ok -> {
                    val only = codeOn(said.value)
                    val draft = readLabel(said.value)
                    if (only != null) look(only, "", step is Step.Stuck) else if (draft != null) steps.add(Step.Label(labelFrom(draft, on), photo)) else note = S.Pack.unreadable
                }
                is Said.No -> if (said.status == 422) {
                    steps.add(Step.Label((on?.let(::draftOf) ?: blankDraft(code)).copy(photo = up.value.id), photo))
                    note = S.Pack.unreadable
                } else note = if (said.status == 502) S.Pack.unseen else S.offline
            }
        }
    }

    fun save(draft: Draft) = go(Work.SAVING) {
        when (val said = engine.tell { it.send("POST", "/v1/products", bodyOf(draft), 20_000) }) {
            is Said.No -> note = if (said.status == 400) S.Pack.failed else S.offline
            is Said.Ok -> {
                val product = readProduct(said.value) ?: readProduct(said.value.obj("product"))
                if (product == null) note = S.Pack.failed else {
                    while (steps.size > 1) steps.removeAt(steps.lastIndex)
                    steps.add(amountOf(product, null))
                }
            }
        }
    }

    fun log(it: Step.Amount) {
        val much = typed(it.amount) ?: return
        go(Work.SAVING) {
            when (val said = engine.tell { hub -> hub.send("POST", "/v1/products/${it.product.id}/log", jsonOf("amount" to much, "unit" to it.unit, "client_id" to it.key, "source" to "app"), 20_000) }) {
                is Said.No -> note = if (said.status == 400) S.Pack.failed else S.offline
                is Said.Ok -> {
                    rooms.again("meals")
                    onLogged()
                }
            }
        }
    }
}

@Composable
fun Scan(onBack: () -> Unit) {
    val diablo = LocalDiablo.current
    val scope = rememberCoroutineScope()
    val leave by rememberUpdatedState(onBack)
    val at = remember { Scanning(diablo.engine, diablo.rooms, scope) { leave() } }
    val shots = rememberShots(1, { at.note = it }) { at.read(it.first()) }
    val step = at.step
    BackHandler(at.steps.size > 1 || at.work == Scanning.Work.FINDING || at.work == Scanning.Work.READING) { at.undo() }
    val title = when (step) {
        is Step.Amount -> S.Pack.product
        is Step.Label -> S.Pack.label
        else -> S.Pack.scan
    }
    RoomPage(
        title, { if (!at.undo()) onBack() },
        foot = {
            when (step) {
                is Step.Amount -> BigButton(if (step.loggedAt != null) S.Pack.again else S.Pack.log, Modifier.fillMaxWidth(), enabled = at.work == null && step.product.name.isNotEmpty() && eaten(step.product, step.amount, step.unit) != null) { at.log(step) }
                is Step.Label -> BigButton(S.save, Modifier.fillMaxWidth(), enabled = at.work == null && step.draft.ready) { at.save(step.draft) }
                else -> Unit
            }
        },
        first = { wide ->
            State(at)
            when (step) {
                Step.Look -> {
                    Finder(Modifier.aspectRatio(if (wide) 1f else 4f / 3f), at::seen)
                    if (!wide) Code(at)
                }
                is Step.Stuck -> {
                    Icon(Glyph.BARCODE, tint = Tint.attention, size = 56.dp)
                    Say(S.Pack.trouble[step.why].orEmpty(), Type.head)
                    if (step.why == "offline" || step.why == "busy") BigButton(S.retry, enabled = at.work == null, glyph = Glyph.AGAIN) { at.find(step.text, step.kind, over = true) }
                }
                is Step.Amount -> Much(step, at)
                is Step.Label -> {
                    step.shot?.let { Shot(Attached(name = "label.jpg", mediaType = "image/jpeg", local = it.path)) } ?: step.draft.photo?.let { Shot(Attached(id = it, name = "label.jpg", mediaType = "image/jpeg")) }
                    Names(step, at)
                }
            }
        },
        second = { wide ->
            when (step) {
                Step.Look -> {
                    if (wide) Code(at)
                    Photos(shots)
                }
                is Step.Stuck -> {
                    Photos(shots)
                    Chip(S.Pack.byHand, glyph = Glyph.EDIT) { at.steps.add(Step.Label(blankDraft(step.code), null)) }
                }
                is Step.Amount -> {
                    Per(step.product)
                    if (step.product.missing.isNotEmpty()) {
                        Say(S.Pack.missing(step.product.missing.joinToString { nameOf(it).lowercase() }), Type.sub.strong.ink(Tint.attention))
                        Photos(shots)
                    }
                    Chip(S.Pack.edit, glyph = Glyph.EDIT) { at.steps.add(Step.Label(draftOf(step.product), null)) }
                }
                is Step.Label -> Numbers(step, at)
            }
        },
    )
}

@Composable
private fun State(at: Scanning) {
    val work = at.work
    if (work == Scanning.Work.FINDING || work == Scanning.Work.READING) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Dots(Tint.thinking)
        Say(if (work == Scanning.Work.FINDING) S.Pack.finding else S.Pack.reading, Type.row.strong, Modifier.weight(1f))
        Chip(S.cancel) { at.undo() }
    }
    at.note?.let { Say(it, Type.row.strong.ink(Tint.attention)) }
}

@Composable
private fun Code(at: Scanning) {
    var code by remember { mutableStateOf("") }
    val focus = LocalFocusManager.current
    val go = {
        focus.clearFocus()
        at.find(code, "")
    }
    Field(code, { t -> code = t.filter { it.isDigit() || it == ' ' }.take(20) }, S.Pack.code, lines = 1) { if (code.isNotBlank()) Chip(S.Pack.find, Modifier.padding(end = 4.dp), strong = false, enabled = at.work == null) { go() } }
}

@Composable
private fun Photos(shots: Shots) = FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
    Chip(S.Pack.take, glyph = Glyph.CAMERA, onClick = shots.take)
    Chip(S.Pack.choose, glyph = Glyph.PICTURE, onClick = shots.choose)
}

@Composable
private fun Shot(file: Attached) {
    rememberPicture(file).image?.let { Image(it, null, Modifier.fillMaxWidth().heightIn(max = 240.dp).clip(Shape.card), contentScale = ContentScale.Crop) }
}

private fun nameOf(key: String) = if (key == "kcal") S.Food.energy else S.Food.nutrients[key] ?: key
private fun unitOf(key: String) = if (key == "kcal") "kcal" else if (key.endsWith("_mg")) "mg" else "g"

@Composable
private fun Much(step: Step.Amount, at: Scanning) {
    val p = step.product
    val sum = eaten(p, step.amount, step.unit)
    val change = { amount: String, unit: String -> at.replace(step.copy(amount = amount, unit = unit, key = "product-${UUID.randomUUID()}")) }
    Column {
        Say(p.name.ifEmpty { S.Pack.unnamed }, Type.head)
        if (p.brand.isNotEmpty()) Say(p.brand, Type.row.quiet)
    }
    step.loggedAt?.let { Say(S.Pack.logged(clock(it)), Type.sub.strong.ink(Tint.attention)) }
    Card(Modifier.fillMaxWidth(), gap = 16.dp) {
        Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            Fit(sum?.kcal?.let { thousands(it.roundToInt()) } ?: "-", Type.number(52))
            Say("kcal", Type.sub.quiet, Modifier.padding(bottom = 9.dp))
        }
        Shares(sum?.kcal?.roundToInt(), sum?.n.orEmpty(), 1f, 24.dp)
        Legend(Macro.entries.map { Key(S.Food.nutrients.getValue(it.key), it.ink, sum?.n?.get(it.key)?.let { v -> "${plainNumber(v)} g" } ?: "-") })
        val step1 = if (step.unit == "g" || step.unit == "ml") 10.0 else 0.5
        val nudge = { by: Double -> change(plainNumber(((typed(step.amount) ?: 0.0) + by).coerceAtLeast(if (step1 == 10.0) 5.0 else 0.5)), step.unit) }
        Row(Modifier.fillMaxWidth().clip(Shape.control).background(Tint.press).padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(Glyph.MINUS, S.Train.fewer) { nudge(-step1) }
            BasicTextField(
                step.amount, { t -> change(t.filter { it.isDigit() || it == '.' || it == ',' }.take(7), step.unit) }, Modifier.weight(1f).padding(vertical = 10.dp).semantics { contentDescription = S.Pack.amount }, textStyle = Type.number(32).copy(textAlign = TextAlign.Center),
                singleLine = true, cursorBrush = SolidColor(Tint.listening), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Done),
            )
            IconButton(Glyph.PLUS, S.Train.more) { nudge(step1) }
        }
        if (p.units.size > 1) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (u in p.units) {
                val size = if (u == "serving") p.serving else if (u == "pack") p.pack else null
                val on = u == step.unit
                Chip(S.Pack.units.getValue(u) + size?.let { " (${plainNumber(it.amount)} ${it.unit})" }.orEmpty(), fill = if (on) Tint.listening.copy(alpha = 0.3f) else Tint.press) { if (!on) change(startAmount(p, u), u) }
            }
        }
    }
}

@Composable
private fun Per(p: Product) {
    val grams = FIELDS.filter { it != "kcal" }.mapNotNull { k -> p.n[k]?.let { k to it } }
    val most = grams.maxOfOrNull { it.second }?.coerceAtLeast(1.0) ?: return
    Titled(S.Pack.per.toMap().getValue(p.basis), trailing = { p.kcal?.let { Say("${it.roundToInt()} kcal", Type.sub.strong.tabular) } }) {
        for ((k, v) in grams) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Say(nameOf(k), Type.sub.strong, Modifier.width(104.dp), lines = 1)
            Box(Modifier.weight(1f)) { Box(Modifier.fillMaxWidth((v / most).toFloat().coerceIn(0.01f, 1f)).height(10.dp).clip(Shape.tick).background(Macro.entries.firstOrNull { it.key == k }?.ink ?: Tint.hisLine)) }
            Say("${plainNumber(v)} g", Type.sub.strong.tabular.copy(textAlign = TextAlign.End), Modifier.width(58.dp))
        }
    }
}

@Composable
private fun Names(step: Step.Label, at: Scanning) {
    val d = step.draft
    val change = { next: Draft -> at.replace(step.copy(draft = next)) }
    d.owners?.let { owners ->
        Say(S.Pack.whose, Type.title)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (o in owners) Chip(listOf(o.name, o.brand).filter { it.isNotEmpty() }.joinToString(), fill = if (o.id == d.id) Tint.listening.copy(alpha = 0.3f) else Tint.press) { change(d.copy(id = o.id, name = o.name, brand = o.brand)) }
        }
    }
    Field(d.name, { change(renamed(d, it.take(80))) }, S.Pack.name, lines = 2)
    Field(d.brand, { change(d.copy(brand = it.take(60))) }, S.Pack.brand, lines = 1)
}

@Composable
private fun Numbers(step: Step.Label, at: Scanning) {
    val d = step.draft
    val change = { next: Draft -> at.replace(step.copy(draft = next)) }
    Segments(S.Pack.per, if ("basis" in d.doubts) "" else d.basis, Modifier.fillMaxWidth()) { change(d.copy(basis = it, doubts = d.doubts - "basis")) }
    Column(Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised).padding(vertical = 6.dp)) {
        for (k in FIELDS) Value(nameOf(k), d.values[k].orEmpty(), unitOf(k), warn = k in d.doubts || d.values[k].orEmpty().let { it.isNotBlank() && typed(it) == null }) { change(d.copy(values = d.values + (k to it), doubts = d.doubts - k)) }
    }
    val unit = if (d.basis == "ml") "ml" else "g"
    Column(Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised).padding(vertical = 6.dp)) {
        Sized(S.Pack.serving, d.serving, unit) { change(d.copy(serving = it)) }
        Sized(S.Pack.pack, d.pack, unit) { change(d.copy(pack = it)) }
    }
}

@Composable
private fun Sized(name: String, size: Size?, usual: String, onChange: (Size?) -> Unit) {
    var text by remember { mutableStateOf(size?.let { plainNumber(it.amount) }.orEmpty()) }
    var unit by remember { mutableStateOf(size?.unit ?: usual) }
    val tell = { onChange(typed(text)?.takeIf { it > 0 }?.let { Size(it, unit) }) }
    Value(name, text, unit, onUnit = {
        unit = if (unit == "g") "ml" else "g"
        tell()
    }) {
        text = it
        tell()
    }
}

@Composable
private fun Value(name: String, value: String, unit: String, warn: Boolean = false, onUnit: (() -> Unit)? = null, onChange: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 5.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Say(name, Type.body.strong.ink(if (warn) Tint.attention else Tint.text), Modifier.weight(1f))
        Box(Modifier.width(92.dp).clip(Shape.field).background(if (warn) Tint.attention.copy(alpha = 0.2f) else Tint.press).padding(horizontal = 12.dp, vertical = 11.dp)) {
            BasicTextField(value, { t -> onChange(t.filter { it.isDigit() || it == '.' || it == ',' }.take(7)) }, Modifier.fillMaxWidth().semantics { contentDescription = name }, textStyle = Type.body.strong.tabular.copy(textAlign = TextAlign.End), singleLine = true, cursorBrush = SolidColor(Tint.listening), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
        }
        Box(Modifier.width(38.dp).clip(Shape.field).clickable(enabled = onUnit != null, role = Role.Button) { onUnit?.invoke() }.padding(vertical = 8.dp)) { Say(unit, Type.sub.strong.ink(if (onUnit != null) Tint.listening else Tint.sub)) }
    }
}
