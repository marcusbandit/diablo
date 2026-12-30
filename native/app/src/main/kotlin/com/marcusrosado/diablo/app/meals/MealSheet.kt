package com.marcusrosado.diablo.app.meals

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.Photo
import com.marcusrosado.diablo.app.chat.photo
import com.marcusrosado.diablo.app.ui.*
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
        Flow {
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
    Figure(thousands(kcal), "kcal", size = 44) {
        Spacer(Modifier.weight(1f))
        at?.let { Say(it, Type.sub.quiet.tabular, Modifier.alignByBaseline()) }
    }
    Split(kcalParts(kcal, sum), tall = 22.dp)
    Legend(Macro.entries.map { Key(S.Food.nutrients.getValue(it.key), it.ink, "${sum.getValue(it.key).roundToInt()} g") })
    Field(name, { name = it }, S.Food.what, lines = 2)
    val most = now.maxOfOrNull { it.kcal ?: 0.0 }?.coerceAtLeast(1.0) ?: 1.0
    Entries(edits.mapIndexed { i, edit ->
        val food = now[i]
        Entry(
            body = { Cell(edit.name, { edits[i] = edit.copy(name = it) }, S.Food.foodName, Modifier.fillMaxWidth(), Type.body, S.Food.foodName, lines = 2) },
            trail = {
                Cell(edit.grams, { text -> edits[i] = edit.copy(grams = text.filter { it.isDigit() || it == '.' || it == ',' }.take(6)) }, S.Food.weight, Modifier.width(72.dp), Type.body.strong, "0", number = true, fill = Tint.press)
                Say(food.unit, Type.small.quiet)
                IconButton(Glyph.CLOSE, "${S.remove} ${edit.name}", tint = Tint.dim) { edits.removeAt(i) }
            },
            under = {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Split(kcalParts(food.kcal?.roundToInt(), food.n), Modifier.weight(1f), ((food.kcal ?: 0.0) / most).toFloat(), 7.dp)
                    Say(food.kcal?.let { thousands(it.roundToInt()) } ?: "-", Type.small.strong.tabular.copy(textAlign = TextAlign.End), Modifier.width(40.dp))
                }
            },
        )
    } + Entry(S.Food.addFood, lead = { Icon(Glyph.PLUS) }) { edits.add(Edit("", "", null)) })
    if (kitchen.work != null) Busy(S.Food.estimating)
    Fault(kitchen.fault)
    actions(name, edits.toList())
}

@Composable
private fun Pictures(photos: List<String>) {
    if (photos.size == 1) Photo(photo(photos[0]), Modifier.fillMaxWidth().height(200.dp))
    if (photos.size > 1) Shelf(by = 20.dp, gap = 8.dp) { for (one in photos) Photo(photo(one), Modifier.size(148.dp), side = 640, blank = true) }
}
