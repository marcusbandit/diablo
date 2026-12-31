package com.marcusrosado.diablo.core.room

import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.whole
import kotlinx.serialization.json.JsonObject

const val GROCERIES = "groceries"
const val MOST_AT_ONCE = 30
private const val LONGEST = 60
private val SPLIT = Regex("""\n|(?<!\d),|,(?!\d)""")
private val SPACE = Regex("""\s+""")
private val SIGNS = Regex("""[^\p{L}\p{N}_ ]+""")
private val ENDS = charArrayOf('.', ',', ';', ':')
private val AND = Regex("""^\s*and\s+""", RegexOption.IGNORE_CASE)

data class Grocery(val id: Long, val name: String)

data class Often(val name: String, val times: Int)

data class Groceries(val need: List<Grocery> = emptyList(), val got: List<Grocery> = emptyList(), val home: List<Grocery> = emptyList(), val often: List<Often> = emptyList())

data class Ticked(val item: Grocery, val on: Boolean)

enum class Fate { BOUGHT, UNBOUGHT, REMOVE, USED, TOSSED }

sealed interface Errand {
    data class Want(val items: List<Grocery>) : Errand
    data class Mark(val fate: Fate, val item: Grocery) : Errand
    data object Clear : Errand
}

private fun items(o: JsonObject, key: String) = o.objects(key).mapNotNull { x -> x.whole("id")?.let { Grocery(it, x.text("name")) }?.takeIf { it.name.isNotEmpty() } }

fun readGroceries(o: JsonObject?): Groceries? = o?.objects("objects")?.firstOrNull { it.text("kind") == GROCERIES }?.let { b ->
    Groceries(items(b, "need"), items(b, "got"), items(b, "home"), b.objects("often").filter { it.text("name").isNotEmpty() }.map { Often(it.text("name"), it.whole("times")?.toInt() ?: 0) })
}

fun groceryName(raw: String): String = raw.replace(SPACE, " ").trim().trim(*ENDS).take(LONGEST).trim().replaceFirstChar(Char::uppercase)

fun groceryKey(name: String): String = groceryName(name).lowercase().replace(SIGNS, "").trim()

fun groceryNames(raw: String): List<String> = raw.split(SPLIT).mapIndexed { i, one -> groceryName(if (i > 0) one.replace(AND, "") else one) }.filter { groceryKey(it).isNotEmpty() }.distinctBy(::groceryKey)

fun spokenGroceries(before: String, heard: String): String = listOf(before, heard).map { it.trim().trim(*ENDS).trim() }.filter { it.isNotEmpty() }.joinToString(", ")

private infix fun Grocery.same(other: Grocery) = id == other.id || (id < 0 || other.id < 0) && groceryKey(name) == groceryKey(other.name)

private fun List<Grocery>.without(item: Grocery) = filterNot { it same item }

private fun List<Grocery>.inOrder(item: Grocery): List<Grocery> {
    val at = if (item.id < 0) size else indexOfFirst { it.id < 0 || it.id > item.id }.takeIf { it >= 0 } ?: size
    return take(at) + item + drop(at)
}

private fun Groceries.want(item: Grocery): Groceries {
    val key = groceryKey(item.name)
    if (key.isEmpty() || need.any { groceryKey(it.name) == key }) return this
    val ticked = got.firstOrNull { groceryKey(it.name) == key }
    return copy(need = need.inOrder(ticked ?: item), got = got.filter { it != ticked }, often = often.filter { groceryKey(it.name) != key })
}

fun Groceries.after(errand: Errand): Groceries = when (errand) {
    is Errand.Want -> errand.items.fold(this) { all, item -> all.want(item) }
    Errand.Clear -> copy(got = emptyList(), home = got + home)
    is Errand.Mark -> {
        val item = errand.item
        when (errand.fate) {
            Fate.BOUGHT -> need.firstOrNull { it same item }?.let { copy(need = need.without(it), got = listOf(it) + got) } ?: this
            Fate.UNBOUGHT -> got.firstOrNull { it same item }?.let { copy(got = got.without(it), need = need.inOrder(it)) } ?: this
            Fate.REMOVE -> copy(need = need.without(item), got = got.without(item))
            Fate.USED, Fate.TOSSED -> copy(got = got.without(item), home = home.without(item))
        }
    }
}

private fun ask(action: String, args: JsonObject = jsonOf()) = jsonOf("module" to GROCERIES, "action" to action, "args" to args)

fun Groceries.ask(errand: Errand): JsonObject? = when (errand) {
    is Errand.Want -> ask("add", jsonOf("names" to errand.items.map { it.name }))
    Errand.Clear -> ask("clear")
    is Errand.Mark -> {
        val id = errand.item.id.takeIf { it > 0 } ?: (need + got + home).firstOrNull { it same errand.item }?.id
        id?.let { ask(errand.fate.name.lowercase(), jsonOf("id" to it)) }
    }
}

fun Groceries.seating(now: Groceries): Groceries = copy(need = need + (now.need + now.got).filter { one -> (need + got).none { it same one } })

fun Groceries.rows(seats: Groceries? = null): Pair<List<Ticked>, List<Ticked>> {
    val all = need.map { Ticked(it, false) } + got.map { Ticked(it, true) }
    if (seats == null) return all.partition { !it.on }
    val seated = { from: List<Grocery> -> from.mapNotNull { seat -> all.firstOrNull { it.item same seat } } }
    val top = seated(seats.need)
    val low = seated(seats.got)
    val (need, got) = (all - top.toSet() - low.toSet()).partition { !it.on }
    return top + need to low + got
}
