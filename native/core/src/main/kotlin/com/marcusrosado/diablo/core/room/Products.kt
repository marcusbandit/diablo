package com.marcusrosado.diablo.core.room

import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.flag
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import kotlinx.serialization.json.JsonObject

data class Size(val amount: Double, val unit: String)
data class Product(val id: Long, val code: String?, val name: String, val brand: String, val basis: String, val serving: Size?, val pack: Size?, val kcal: Double?, val n: Amounts, val units: List<String>, val missing: List<String>)

sealed interface Scanned {
    data class Found(val product: Product, val loggedAt: Double?) : Scanned
    data class Trouble(val why: String, val code: String?) : Scanned
}

data class Owner(val id: Long, val name: String, val brand: String)

data class Draft(val id: Long?, val code: String?, val name: String, val brand: String, val basis: String, val serving: Size?, val pack: Size?, val values: Map<String, String>, val doubts: Set<String>, val photo: String?, val owners: List<Owner>? = null) {
    val ready: Boolean get() = name.isNotBlank() && "basis" !in doubts && FIELDS.any { typed(values[it].orEmpty()) != null } && FIELDS.none { values[it].orEmpty().isNotBlank() && typed(values[it].orEmpty()) == null }
}

val FIELDS = listOf("kcal", "fat_g", "saturated_fat_g", "carbs_g", "sugar_g", "fibre_g", "protein_g", "salt_g")

private fun size(o: JsonObject?): Size? = o?.number("amount")?.takeIf { it > 0 }?.let { a -> o.text("unit").takeIf { it == "g" || it == "ml" }?.let { Size(a, it) } }

fun readProduct(o: JsonObject?): Product? {
    val basis = o?.text("basis")?.takeIf { it in setOf("g", "ml", "serving") } ?: return null
    val values = o.obj("values")
    return Product(o.whole("id") ?: return null, o.text("code").ifEmpty { null }, o.text("name"), o.text("brand"), basis, size(o.obj("serving")), size(o.obj("pack")), values?.number("kcal"), amounts(values), o.texts("units").filter { it in setOf("serving", "g", "ml", "pack") }, o.texts("missing"))
}

fun readScan(o: JsonObject?): Scanned? {
    if (o == null) return null
    readProduct(o.obj("product"))?.let { return Scanned.Found(it, o.number("logged_at")) }
    val why = o.text("state").takeIf { it in setOf("no_code", "wrong_code", "missing", "offline", "busy") } ?: return null
    return Scanned.Trouble(if (why == "missing" && o.flag("own")) "own" else why, o.text("code").ifEmpty { null })
}

fun typed(s: String): Double? = s.trim().replace(',', '.').takeIf { Regex("\\d+\\.?\\d*|\\.\\d+").matches(it) }?.toDoubleOrNull()

data class Eaten(val kcal: Double?, val n: Amounts, val size: Size?)

fun eaten(p: Product, text: String, unit: String): Eaten? {
    val amount = typed(text)?.takeIf { it > 0 } ?: return null
    if ((unit == "serving" || unit == "pack") && amount > 50) return null
    var much = amount
    var of = unit
    if (of == "pack") {
        val pack = p.pack ?: return null
        much *= pack.amount
        of = pack.unit
    }
    val (times, size) = when {
        of == "serving" && p.basis == "serving" -> much to p.serving?.let { Size(much * it.amount, it.unit) }
        of == "serving" -> {
            val s = p.serving ?: return null
            if (s.unit != p.basis) return null
            much * s.amount / 100 to Size(much * s.amount, s.unit)
        }
        p.basis == "serving" -> p.serving?.takeIf { it.unit == of }?.let { much / it.amount to Size(much, of) } ?: return null
        p.basis == of -> much / 100 to Size(much, of)
        else -> return null
    }
    if (size != null && (size.amount < 0.5 || size.amount > 5000)) return null
    return Eaten(p.kcal?.let { Math.round(it * times).toDouble() }, p.n.mapValues { Math.round(it.value * times * 10) / 10.0 }, size)
}

fun startAmount(p: Product, unit: String): String = if (unit == "serving" || unit == "pack") "1" else p.serving?.takeIf { it.unit == unit }?.let { plainNumber(it.amount) } ?: "100"

fun blankDraft(code: String?) = Draft(null, code, "", "", "g", null, null, emptyMap(), emptySet(), null)

fun draftOf(p: Product) = Draft(p.id, p.code, p.name, p.brand, p.basis, p.serving, p.pack, FIELDS.mapNotNull { k -> (if (k == "kcal") p.kcal else p.n[k])?.let { k to plainNumber(it) } }.toMap(), emptySet(), null)

fun readLabel(o: JsonObject?): Draft? {
    val d = o?.obj("draft") ?: return null
    val values = d.obj("values")
    return Draft(o.whole("product"), d.text("code").ifEmpty { null }, d.text("name"), d.text("brand"), d.text("basis").ifEmpty { "g" }, size(d.obj("serving")), size(d.obj("pack")), FIELDS.mapNotNull { k -> values?.number(k)?.let { k to plainNumber(it) } }.toMap(), d.texts("doubts").toSet(), d.text("photo").ifEmpty { null },
        if (o.text("belongs") == "ask") o.objects("choices").mapNotNull { c -> c.whole("id")?.let { Owner(it, c.text("name"), c.text("brand")) } }.filter { it.name.isNotEmpty() } else null)
}

fun codeOn(o: JsonObject?): String? = o?.takeIf { it.text("state") == "code" }?.text("code")?.ifEmpty { null }

fun labelFrom(d: Draft, p: Product?): Draft {
    if (p == null || p.code != null || d.id == p.id || d.code != null) return d
    val plain = { s: String -> s.lowercase().filter { it.isLetterOrDigit() } }
    if (d.name.isBlank() || plain(d.name) == plain(p.name)) return d.copy(id = p.id, name = p.name.ifEmpty { d.name }, brand = p.brand.ifEmpty { d.brand }, owners = null)
    return d.copy(id = null, owners = listOf(Owner(p.id, p.name, p.brand)) + d.owners.orEmpty().filter { it.id != p.id })
}

fun renamed(d: Draft, name: String): Draft = if (d.owners != null && d.id != null) d.copy(id = null, brand = "", name = name) else d.copy(name = name)

fun bodyOf(d: Draft): JsonObject = jsonOf(
    "id" to d.id, "code" to d.code, "name" to d.name.trim(), "brand" to d.brand.trim(), "basis" to d.basis, "serving" to d.serving?.let { jsonOf("amount" to it.amount, "unit" to it.unit) },
    "pack" to d.pack?.let { jsonOf("amount" to it.amount, "unit" to it.unit) }, "values" to FIELDS.mapNotNull { k -> typed(d.values[k].orEmpty())?.let { k to it } }.toMap(), "photo" to d.photo,
)

fun scansOn(o: JsonObject?): Boolean = o?.objects("components")?.firstOrNull { it.text("id") == "products" }?.flag("on") == true

class Gate(private val lingerMs: Long = 2_500) {
    private var shut = false
    private var last = ""
    private var seen = 0L

    fun take(text: String, now: Long): Boolean {
        if (text.isEmpty() || shut) return false
        val lingers = text == last && now - seen < lingerMs
        if (text == last) seen = now
        if (lingers) return false
        shut = true
        last = text
        seen = now
        return true
    }

    fun open(now: Long) {
        shut = false
        seen = now
    }
}
