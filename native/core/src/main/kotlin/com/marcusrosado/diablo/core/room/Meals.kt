package com.marcusrosado.diablo.core.room

import com.marcusrosado.diablo.core.flag
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import java.time.LocalDate
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlinx.serialization.json.JsonObject

enum class Macro(val key: String, val kcal: Int) { PROTEIN("protein_g", 4), CARBS("carbs_g", 4), FAT("fat_g", 9) }

val NUTRIENTS = listOf("protein_g", "carbs_g", "fat_g", "saturated_fat_g", "fibre_g", "sugar_g", "salt_g", "calcium_mg", "iron_mg", "potassium_mg", "vitamin_c_mg", "creatine_g")
val MINOR = listOf("fibre_g", "sugar_g", "saturated_fat_g", "salt_g", "potassium_mg", "calcium_mg", "iron_mg", "vitamin_c_mg")

typealias Amounts = Map<String, Double>

fun amounts(o: JsonObject?): Amounts = if (o == null) emptyMap() else NUTRIENTS.mapNotNull { k -> o.number(k)?.takeIf { it >= 0 }?.let { k to it } }.toMap()

data class Burned(val kcal: Int, val until: Double, val state: String)

data class Goal(val key: String, val kind: String, val unit: String, val low: Double?, val high: Double?, val why: String)

data class MealDay(
    val day: LocalDate,
    val state: String,
    val kcal: Int?,
    val entries: Int,
    val nutrients: Amounts,
    val have: Amounts,
    val burned: Burned?,
    val balance: Int?,
    val marks: Map<String, String>,
) {
    val known: Boolean get() = kcal != null && entries > 0
    val whole: Boolean get() = state == "whole" && burned?.state == "whole" && balance != null

    fun lacks(key: String): Boolean = (have[key] ?: 0.0) < entries
}

data class Pace(val days: Int, val eaten: Int, val burned: Int, val balance: Int, val kgWeek: Double, val rough: Boolean)

data class Food(val name: String, val grams: Double?, val kcal: Double?, val n: Amounts, val unit: String, val raw: JsonObject)

data class Meal(
    val id: Long,
    val ts: Double,
    val what: String,
    val kcal: Int?,
    val items: List<Food>,
    val nutrients: Amounts,
    val partial: Boolean,
    val photos: List<String>,
    val app: String,
    val twin: Boolean,
) {
    val photo: String? get() = photos.firstOrNull()
}

const val PHOTO_MOST = 6
const val PHOTO_CAP = 10

data class PhotoRule(val on: Boolean = true, val most: Int = PHOTO_MOST)

fun readPhotoRule(o: JsonObject?): PhotoRule = if (o == null) PhotoRule() else PhotoRule(o["on"] == null || o.flag("on"), (o.whole("most")?.toInt() ?: PHOTO_MOST).coerceIn(1, PHOTO_CAP))

fun photosOf(o: JsonObject): List<String> = o.texts("photos").filter { it.isNotEmpty() }.ifEmpty { listOfNotNull(o.text("photo").ifEmpty { null }) }.distinct()

fun photoAsk(files: List<String>, note: String) = jsonOf("file" to files.firstOrNull(), "files" to files, "note" to note.trim().ifEmpty { null })

data class MealLog(val today: LocalDate, val first: LocalDate?, val days: List<MealDay>, val goals: List<Goal>, val pace: Pace?, val detail: LocalDate?, val meals: List<Meal>, val photos: PhotoRule = PhotoRule()) {
    fun on(day: LocalDate): MealDay? = days.firstOrNull { it.day == day }
    fun goal(key: String): Goal? = goals.firstOrNull { it.key == key }
}

private fun mealDay(o: JsonObject): MealDay? {
    val day = isoDay(o.text("day")) ?: return null
    val b = o.obj("burned")
    return MealDay(
        day, o.text("state").ifEmpty { "part" }, o.number("kcal")?.roundToInt(), o.whole("entries")?.toInt() ?: 0, amounts(o.obj("nutrients")), amounts(o.obj("have")),
        b?.number("kcal")?.takeIf { it > 0 }?.let { Burned(it.roundToInt(), b.number("until") ?: 0.0, b.text("state").ifEmpty { "part" }) }, o.number("balance")?.roundToInt(),
        o.obj("marks").orEmpty().mapNotNull { (k, v) -> v.obj?.text("state")?.let { k to it } }.toMap(),
    )
}

fun readFood(o: JsonObject): Food? {
    val name = o.text("name").trim().ifEmpty { return null }
    return Food(name, o.number("grams"), o.number("kcal"), amounts(o.obj("n")), if (o.text("unit") == "ml") "ml" else "g", o)
}

fun readMeal(o: JsonObject): Meal? = Meal(
    o.whole("id") ?: return null, o.number("ts") ?: return null, o.text("what"), o.number("kcal")?.roundToInt(), o.objects("items").mapNotNull(::readFood), amounts(o.obj("nutrients")),
    o.flag("partial"), photosOf(o), o.text("app"), o.number("twin") != null,
)

fun readMealLog(o: JsonObject?): MealLog? {
    val today = isoDay(o?.text("today")) ?: return null
    val p = o!!.obj("pace")
    val detail = o.obj("detail")
    return MealLog(
        today, isoDay(o.text("first")), o.objects("days").mapNotNull(::mealDay),
        o.objects("goals").filter { it.text("key") != "kcal" }.map { Goal(it.text("key"), it.text("kind"), it.text("unit"), it.number("low"), it.number("high"), it.text("why")) },
        p?.takeIf { it.whole("days") != null && it.number("balance") != null && it.number("kg_week") != null }
            ?.let { Pace(it.whole("days")!!.toInt(), (it.number("eaten") ?: 0.0).roundToInt(), (it.number("burned") ?: 0.0).roundToInt(), it.number("balance")!!.roundToInt(), it.number("kg_week")!!, it.flag("rough")) },
        isoDay(detail?.text("day")), detail?.objects("meals").orEmpty().mapNotNull(::readMeal).sortedBy { it.ts }, readPhotoRule(o.obj("photos")),
    )
}

const val EVEN_KCAL = 50

enum class Side { DEFICIT, EVEN, SURPLUS }

fun sideOf(balance: Int): Side = if (abs(balance) < EVEN_KCAL) Side.EVEN else if (balance < 0) Side.DEFICIT else Side.SURPLUS

fun energyOf(n: Amounts): Map<Macro, Double> = Macro.entries.associateWith { (n[it.key] ?: 0.0) * it.kcal }

fun sharesOf(kcal: Int, n: Amounts): List<Pair<Macro?, Double>> {
    val by = energyOf(n)
    val sum = by.values.sum()
    if (sum <= 0) return listOf(null to kcal.toDouble())
    val scale = if (sum > kcal) kcal / sum else 1.0
    val parts = Macro.entries.map { it to by.getValue(it) * scale }
    val rest = kcal - parts.sumOf { it.second }
    return if (rest > kcal * 0.06) parts + (null to rest) else Macro.entries.map { it to by.getValue(it) / sum * kcal }
}

data class Average(val days: Int, val eaten: Int, val burned: Int) {
    val balance: Int get() = eaten - burned
}

fun averageOf(days: List<MealDay>): Average? {
    val full = days.filter { it.whole }
    if (full.isEmpty()) return null
    return Average(full.size, full.map { it.kcal!! }.average().roundToInt(), full.map { it.burned!!.kcal }.average().roundToInt())
}

fun usualBurn(log: MealLog): Int? = log.days.filter { it.day != log.today && it.burned?.state == "whole" }.map { it.burned!!.kcal }.takeIf { it.size >= 2 }?.average()?.roundToInt()

data class Reach(val part: Float, val aim: Float, val over: Boolean, val met: Boolean)

fun reachOf(goal: Goal, value: Double, running: Boolean): Reach {
    val most = goal.high
    val least = goal.low
    val top = when {
        goal.kind == "floor" && least != null -> least
        most != null -> most
        else -> return Reach(0f, 1f, over = false, met = false)
    }
    val span = maxOf(top, value).coerceAtLeast(1e-6)
    val over = most != null && value > most
    val met = !over && (least == null || value >= least) && (!running || goal.kind != "ceiling")
    return Reach((value / span).toFloat(), (top / span).toFloat(), over, met)
}

data class Edit(val name: String, val grams: String, val base: Food?) {
    val weight: Double? get() = grams.replace(',', '.').toDoubleOrNull()?.takeIf { it > 0 && it <= 5000 }
}

private fun key(s: String) = s.lowercase().filter { it.isLetterOrDigit() }
private fun tenth(x: Double) = Math.round(x * 10) / 10.0

fun editOf(f: Food): Edit = Edit(f.name, f.grams?.let(::plainNumber).orEmpty(), f)

fun foodOf(e: Edit): Food {
    val base = e.base
    val grams = e.weight
    if (base == null || key(base.name) != key(e.name)) return Food(e.name.trim(), grams, null, emptyMap(), "g", jsonOf())
    val of = base.grams ?: return if (grams == null || base.raw.whole("product") != null) base else base.copy(grams = grams, kcal = null, n = emptyMap())
    val k = (grams ?: of) / of
    return base.copy(grams = grams ?: of, kcal = base.kcal?.let { Math.round(it * k).toDouble() }, n = base.n.mapValues { tenth(it.value * k) })
}

fun itemsOf(edits: List<Edit>): List<JsonObject> = edits.filter { it.name.isNotBlank() }.map { jsonOf("name" to it.name.trim(), "grams" to it.weight, "base" to it.base?.raw) }

object MealActs {
    private fun act(action: String, vararg args: Pair<String, Any?>) = jsonOf("module" to "meals", "action" to action, "args" to jsonOf(*args))
    fun say(text: String, clientId: String) = act("log", "text" to text.trim(), "client_id" to clientId, "chats" to true)
    fun items(edits: List<Edit>, what: String, photos: List<String>, clientId: String) =
        act("log", "items" to itemsOf(edits), "what" to what.trim(), "client_id" to clientId, "chats" to true, "photo" to photos.firstOrNull(), "photos" to photos.takeIf { it.isNotEmpty() })
    fun edit(id: Long, edits: List<Edit>, what: String) = act("edit", "id" to id, "items" to itemsOf(edits), "what" to what.trim())
    fun remove(id: Long) = act("remove", "id" to id)
    fun keep(id: Long) = act("keep", "id" to id)
    fun again(id: Long) = act("reestimate", "id" to id)
}
