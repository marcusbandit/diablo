package com.marcusrosado.diablo.app.meals

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.Field
import com.marcusrosado.diablo.app.chat.rememberPicture
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.room.*
import java.util.UUID
import kotlin.math.roundToInt

@Composable
fun ColumnScope.PlateSheet(plate: Plate, close: () -> Unit) {
    val kitchen = LocalDiablo.current.kitchen
    var sent by remember { mutableStateOf<Triple<String, List<Edit>, String>?>(null) }
    Foods(plate.what, plate.foods, plate.photos, null) { what, edits ->
        BigButton(S.Food.logIt, Modifier.fillMaxWidth(), enabled = ready(edits) && kitchen.work == null) { 
            val now = edits.toList()
            val id = sent?.takeIf { it.first == what && it.second == now }?.third ?: "meal-${UUID.randomUUID()}"
            sent = Triple(what, now, id)
            kitchen.act(MealActs.items(now, what, plate.photos, id)) { if (it) close() }
        }
    }
}

@Composable
fun ColumnScope.MealSheet(meal: Meal, close: () -> Unit) {
    val kitchen = LocalDiablo.current.kitchen
    val free = kitchen.work == null
    Foods(meal.what, meal.items, meal.photos, clock(meal.ts)) { what, edits ->
        val changed = what != meal.what || edits != meal.items.map(::editOf)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (meal.twin) Chip(S.Food.keepBoth, strong = true, enabled = free) { kitchen.act(MealActs.keep(meal.id)) { if (it) close() } }
            if (meal.partial && !changed) Chip(S.Food.reestimate, enabled = free, glyph = Glyph.AGAIN) { kitchen.act(MealActs.again(meal.id)) { if (it) close() } }
            Chip(S.remove, enabled = free, glyph = Glyph.TRASH) { kitchen.act(MealActs.remove(meal.id)) { if (it) close() } }
        }
        BigButton(S.save, Modifier.fillMaxWidth(), enabled = changed && ready(edits) && free) { kitchen.act(MealActs.edit(meal.id, edits, what)) { if (it) close() } }
    }
}

private fun ready(edits: List<Edit>) = edits.any { it.name.isNotBlank() } && edits.none { it.grams.isNotBlank() && it.weight == null }

@Composable
private fun ColumnScope.Foods(what: String, foods: List<Food>, photos: List<String>, at: String?, actions: @Composable ColumnScope.(String, List<Edit>) -> Unit) {
    var name by remember { mutableStateOf(what) }
    val edits = remember { mutableStateListOf(*foods.map(::editOf).toTypedArray()) }
    val kitchen = LocalDiablo.current.kitchen
    val now = edits.map(::foodOf)
    val kcal = now.sumOf { it.kcal ?: 0.0 }.roundToInt()
    val sum = Macro.entries.associate { m -> m.key to now.sumOf { it.n[m.key] ?: 0.0 } }
    Pictures(photos)
    Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Fit(thousands(kcal), Type.number(44))
        Say("kcal", Type.sub.quiet, Modifier.padding(bottom = 7.dp))
        Spacer(Modifier.weight(1f))
        at?.let { Say(it, Type.sub.quiet.tabular, Modifier.padding(bottom = 7.dp)) }
    }
    Shares(kcal, sum, 1f, 22.dp)
    Legend(Macro.entries.map { Key(S.Food.nutrients.getValue(it.key), it.ink, "${sum.getValue(it.key).roundToInt()} g") })
    Field(name, { name = it }, S.Food.what, lines = 2)
    val most = now.maxOfOrNull { it.kcal ?: 0.0 }?.coerceAtLeast(1.0) ?: 1.0
    Column(Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised)) {
        edits.forEachIndexed { i, edit ->
            val food = now[i]
            Column(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 6.dp, bottom = 10.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Line(edit.name, S.Food.foodName, Modifier.weight(1f)) { edits[i] = edit.copy(name = it) }
                    Row(Modifier.width(88.dp).clip(Shape.field).background(Tint.press).padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                        Line(edit.grams, "0", Modifier.weight(1f), number = true) { text -> edits[i] = edit.copy(grams = text.filter { it.isDigit() || it == '.' || it == ',' }.take(6)) }
                        Say(food.unit, Type.small.quiet, Modifier.padding(start = 5.dp))
                    }
                    IconButton(Glyph.CLOSE, "${S.remove} ${edit.name}", tint = Tint.dim, size = 44.dp, icon = 18.dp) { edits.removeAt(i) }
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.padding(end = 12.dp)) {
                    Shares(food.kcal?.roundToInt(), food.n, ((food.kcal ?: 0.0) / most).toFloat(), 7.dp, Modifier.weight(1f))
                    Say(food.kcal?.let { thousands(it.roundToInt()) } ?: "-", Type.small.strong.tabular.copy(textAlign = TextAlign.End), Modifier.width(40.dp))
                }
            }
        }
        Row(
            Modifier.fillMaxWidth().height(52.dp).clickable(role = Role.Button) { edits.add(Edit("", "", null)) }.padding(horizontal = 16.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Icon(Glyph.PLUS, tint = Tint.sub, size = 20.dp)
            Say(S.Food.addFood, Type.body.strong.quiet)
        }
    }
    if (kitchen.work != null) Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
        Dots(Tint.thinking)
        Say(S.Food.estimating, Type.sub.strong)
    }
    kitchen.fault?.let { Say(it, Type.sub.strong.ink(Tint.attention)) }
    actions(name, edits.toList())
}

@Composable
private fun Pictures(photos: List<String>) {
    if (photos.size == 1) rememberPicture(Attached(id = photos[0], name = "photo.jpg", mediaType = "image/jpeg")).image?.let { Image(it, null, Modifier.fillMaxWidth().height(200.dp).clip(Shape.card), contentScale = ContentScale.Crop) }
    if (photos.size > 1) Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for (photo in photos) {
            val image = rememberPicture(Attached(id = photo, name = "photo.jpg", mediaType = "image/jpeg"), 640).image
            if (image != null) Image(image, null, Modifier.size(148.dp).clip(Shape.card), contentScale = ContentScale.Crop) else Box(Modifier.size(148.dp).clip(Shape.card).background(Tint.press))
        }
    }
}

@Composable
private fun Line(value: String, hint: String, modifier: Modifier, number: Boolean = false, onChange: (String) -> Unit) {
    Box(modifier.padding(vertical = 10.dp)) {
        if (value.isEmpty()) Say(hint, Type.body.dim, lines = 1)
        BasicTextField(value, onChange, Modifier.fillMaxWidth().semantics { contentDescription = if (number) S.Food.weight else hint }, textStyle = Type.body.strong, cursorBrush = SolidColor(Tint.listening), maxLines = if (number) 1 else 2, keyboardOptions = if (number) KeyboardOptions(keyboardType = KeyboardType.Decimal) else KeyboardOptions.Default)
    }
}
