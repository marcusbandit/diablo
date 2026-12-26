package com.marcusrosado.diablo.core.room

import com.marcusrosado.diablo.core.flag
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.number
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

enum class Shade { GREEN, YELLOW, RED, NEW;
    companion object {
        fun of(text: String): Shade? = entries.firstOrNull { it.name.equals(text, ignoreCase = true) }
    }
}

data class Ruby(val text: String, val reading: String)
data class Mora(val kana: String, val high: Boolean)
data class Phrase(val moras: List<Mora>, val drop: Boolean, val his: List<List<Pair<Float, Float>>> = emptyList(), val off: Set<Int> = emptySet())
data class Tone(val line: String, val meaning: String, val shade: Shade?, val kind: String, val result: String, val model: String, val take: String, val phrases: List<Phrase>)
data class Open(val id: String, val ask: String, val big: String, val small: String, val question: String, val reading: String, val hear: String, val shade: Shade?, val word: String, val pitch: List<Phrase>?)
data class Was(val line: String, val meaning: String, val right: Boolean, val before: Shade?, val shade: Shade?)
data class Spoken(val mine: Boolean, val text: String, val verdict: String, val clientId: String?, val persona: String?)
data class Moved(val word: String, val reading: String, val meaning: String, val from: Shade, val to: Shade)
data class Round(val asking: Boolean, val right: Int, val missed: Int, val size: Int?, val results: List<String>, val open: Open?, val was: Was?, val tone: Tone?, val lines: List<Spoken>, val persona: String?)
data class Last(val right: Int, val missed: Int, val at: Double, val seconds: Double, val moved: List<Moved>)
data class Coach(val on: Boolean, val round: Round?, val last: Last?, val language: String, val standard: String?)
data class Word(val word: String, val ruby: List<Ruby>, val reading: String, val meaning: String, val days: Int, val shade: Shade)
data class WordList(val need: Int, val words: List<Word>, val off: Map<String, String>) {
    fun of(shade: Shade) = words.filter { it.shade == shade }
}

private val ASKS = mapOf("mean" to "mean", "repeat" to "repeat", "say" to "say", "answer" to "reply")

private fun points(v: JsonElement?): List<List<Pair<Float, Float>>> = v.list.map { mora -> mora.list.mapNotNull { p -> p.list.takeIf { it.size >= 2 }?.let { (it[0].number ?: return@mapNotNull null).toFloat() to (it[1].number ?: return@mapNotNull null).toFloat() } } }

private fun phrases(v: JsonElement?): List<Phrase>? = v.objects.map { p ->
    Phrase(
        p["moras"].list.mapNotNull { m -> m.list.getOrNull(0).text?.ifEmpty { null }?.let { Mora(it, m.list.getOrNull(1).whole == 1L) } }, p.flag("drop"), points(p["his"]),
        p["off"].list.mapNotNull { it.whole?.toInt() }.toSet(),
    )
}.takeIf { all -> all.isNotEmpty() && all.all { it.moras.isNotEmpty() } }

private fun open(o: JsonObject?): Open? {
    val ask = ASKS[o?.text("kind")] ?: return null
    val say = ask == "say"
    val big = o!!.text(if (say) "meaning" else "line").ifEmpty { return null }
    return Open(o.text("id"), ask, big, if (ask == "repeat") o.text("meaning") else "", o.text("question"), if (say) "" else o.text("reading"), o.text("hear"), Shade.of(o.text("colour")), if (say) "" else o.text("word"), if (say) null else phrases(o["pitch"]))
}

private fun tone(o: JsonObject?): Tone? = phrases(o?.get("phrases"))?.let { Tone(o!!.text("line"), o.text("meaning"), Shade.of(o.text("colour")), o.text("kind"), o.text("result"), o.text("model"), o.text("take"), it) }

fun readCoach(o: JsonObject?): Coach? {
    if (o == null || "on" !in o) return null
    val s = o.obj("session")
    val last = o.obj("last")
    val was = s?.obj("was")
    return Coach(
        o.flag("on"),
        s?.let {
            Round(
                it.text("status") == "asking", it.whole("right")?.toInt() ?: 0, it.whole("missed")?.toInt() ?: 0, it.whole("size")?.toInt()?.takeIf { n -> n > 0 }, it.texts("results"), open(it.obj("item")),
                was?.takeIf { w -> w.text("line").isNotEmpty() }?.let { w -> Was(w.text("line"), w.text("meaning"), w.flag("right"), Shade.of(w.text("before")), Shade.of(w.text("colour"))) }, tone(it.obj("item")?.obj("tone")),
                it.objects("lines").filter { l -> l.text("text").isNotEmpty() }.map { l -> Spoken(l.text("role") == "user", l.text("text"), l.text("verdict"), l.text("client_id").ifEmpty { null }, l.text("persona").ifEmpty { null }) }, it.text("persona").ifEmpty { null },
            )
        },
        last?.let {
            Last(it.whole("right")?.toInt() ?: 0, it.whole("missed")?.toInt() ?: 0, it.number("at") ?: 0.0, it.number("seconds") ?: 0.0, it.objects("moved").mapNotNull { m ->
                val from = Shade.of(m.text("from"))
                val to = Shade.of(m.text("to"))
                if (from == null || to == null || from == to || m.text("word").isEmpty()) null else Moved(m.text("word"), m.text("reading"), m.text("meaning"), from, to)
            })
        },
        o.obj("language")?.text("name").orEmpty().ifEmpty { "Japanese" }, o.obj("language")?.text("pitch_standard")?.ifEmpty { null },
    )
}

fun rubyOf(v: JsonElement?): List<Ruby> = v.list.mapNotNull { p -> p.list.let { r -> r.getOrNull(0).text?.let { t -> r.getOrNull(1).text?.let { Ruby(t, it) } } } }

fun readWordList(o: JsonObject?): WordList? {
    val by = o?.obj("words") ?: return null
    val words = Shade.entries.flatMap { shade ->
        by.objects(shade.name.lowercase()).filter { it.text("word").isNotEmpty() }.map { Word(it.text("word"), rubyOf(it["ruby"]), it.text("reading"), it.text("meaning"), it.whole("days")?.toInt() ?: 0, shade) }
    }
    val off = o.obj("said").orEmpty().mapNotNull { (word, how) -> how.obj?.takeIf { it.text("last") == "off" }?.let { word to it.text("problem") } }.toMap()
    return WordList(o.whole("green_days")?.toInt() ?: 3, words, off)
}

enum class Pip { RIGHT, HELP, MISSED, NOW, LATER }

fun pipsOf(round: Round): List<Pip> {
    val done = round.results.mapNotNull { r -> Pip.entries.firstOrNull { it.name.equals(r, ignoreCase = true) } }
    val now = if (round.open != null) listOf(Pip.NOW) else emptyList()
    return done + now + List(((round.size ?: 0) - done.size - now.size).coerceAtLeast(0)) { Pip.LATER }
}

fun verdictOf(verdict: String): Pip? = when (verdict) {
    "right" -> Pip.RIGHT
    "hint", "close" -> Pip.HELP
    "wrong", "give up", "give_up" -> Pip.MISSED
    else -> null
}

data class Exchange(val key: String, val mine: String, val verdict: Pip?, val his: String, val persona: String?)

fun exchangesOf(lines: List<Spoken>): List<Exchange> {
    val out = ArrayList<Exchange>()
    for ((i, line) in lines.withIndex()) {
        val last = out.lastOrNull()
        if (line.mine) out += Exchange(line.clientId ?: "$i", line.text, verdictOf(line.verdict), "", null)
        else if (last != null) out[out.lastIndex] = last.copy(his = "${last.his} ${line.text}".trim(), persona = line.persona ?: last.persona)
        else out += Exchange("$i", "", null, line.text, line.persona)
    }
    return out.asReversed()
}

fun spelled(text: String, ruby: List<Ruby>): List<Pair<String, String?>> {
    val out = ArrayList<Pair<String, String?>>()
    var at = 0
    for (r in ruby) {
        val found = text.indexOf(r.text, at)
        if (found < 0) continue
        if (found > at) out += text.substring(at, found) to null
        out += r.text to r.reading
        at = found + r.text.length
    }
    if (at < text.length) out += text.substring(at) to null
    return out
}

private const val STRONG = "confirming|that's my answer|that is my answer"
private const val WEAK = "confirm|confirmed|i confirm|submit|submit it|send|send it|final answer|done"
private const val SOLO = "i confirm|submit it|send it|final answer"
private const val LOOSE = "yes|yeah|yep|ok|okay"
private const val SEP = "[\\s,.;:!?-]"
private val BARE = Regex("^$SEP*(?:(?:$LOOSE)$SEP+)?(?:$STRONG|$SOLO|(?:$LOOSE)$SEP+(?:$WEAK))$SEP*$", RegexOption.IGNORE_CASE)
private val TAILS = listOf(
    Regex("^(.*\\S)$SEP+(?:(?:$LOOSE)$SEP+)?(?:$STRONG)$SEP*$", RegexOption.IGNORE_CASE),
    Regex("^(.*\\S[,.;:!?])\\s*(?:(?:$LOOSE)$SEP+)?(?:$WEAK)$SEP*$", RegexOption.IGNORE_CASE),
    Regex("^(.*[.!?])\\s*(?:$LOOSE)$SEP*$", RegexOption.IGNORE_CASE),
)

fun confirmed(raw: String): String {
    var words = raw.trim()
    if (BARE.matches(words)) return ""
    var cut = false
    repeat(3) {
        val m = TAILS.firstNotNullOfOrNull { it.find(words) } ?: return@repeat
        words = m.groupValues[1].trim()
        cut = true
    }
    return if (cut) words.trimEnd(' ', ',', ';', ':', '-') else words
}

fun answerBody(text: String, item: String, clientId: String, by: String? = null, wordsMs: Long? = null, sentMs: Long? = null): JsonObject =
    jsonOf("text" to text, "item" to item, "client_id" to clientId, "source" to "app", "spoken" to by?.let { jsonOf("by" to it, "words_ms" to wordsMs, "sent_ms" to sentMs) })
