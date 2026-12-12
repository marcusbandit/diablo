package com.marcusrosado.diablo.watch

import java.net.URI
import java.net.URLDecoder

/** Pairing codes and links read the same way as packages/hub/src/pair.ts. */
object PairCode {
    data class Parsed(val host: String?, val code: String)

    /** Eight letters or digits as the hub wants them, ABCD-EFGH, or null. */
    fun normalize(input: String): String? {
        val letters = input.uppercase().filter { it in 'A'..'Z' || it in '0'..'9' }
        if (letters.length != 8) return null
        return letters.take(4) + "-" + letters.drop(4)
    }

    /** A typed or spoken code, `diablo://pair?host=..&code=..`, or the hub's own pairing page link. */
    fun parse(input: String): Parsed? {
        val text = input.trim()
        val uri = try {
            URI(text).takeIf { it.scheme != null }
        } catch (_: Exception) {
            null
        } ?: return normalize(spoken(text))?.let { Parsed(null, it) }
        val query = (uri.rawQuery ?: "").split("&").mapNotNull { part ->
            val i = part.indexOf('=')
            if (i <= 0) null else part.take(i) to URLDecoder.decode(part.drop(i + 1), "UTF-8")
        }.toMap()
        val code = normalize(query["code"] ?: "") ?: return null
        return when (uri.scheme.lowercase()) {
            "diablo" -> {
                val host = query["host"]?.trimEnd('/')
                if (host != null && !Regex("^https?://[^/\\s]+", RegexOption.IGNORE_CASE).containsMatchIn(host)) null
                else Parsed(host, code)
            }
            "http", "https" -> Parsed("${uri.scheme}://${uri.rawAuthority}", code)
            else -> null
        }
    }

    fun hubs(named: List<String?>): List<String> =
        named.mapNotNull { it?.trim()?.trimEnd('/') }
            .filter { Regex("^https?://[^/\\s?#]+$", RegexOption.IGNORE_CASE).matches(it) }
            .distinct()

    private val words = mapOf(
        "zero" to "0", "one" to "1", "two" to "2", "three" to "3", "four" to "4",
        "five" to "5", "six" to "6", "seven" to "7", "eight" to "8", "nine" to "9",
    )

    /** A code read aloud comes back as words and spaced letters: "A B C D dash 4 five". */
    private fun spoken(text: String): String =
        text.split(Regex("[\\s,.-]+")).joinToString("") { word ->
            words[word.lowercase()] ?: if (word.equals("dash", true) || word.equals("hyphen", true)) "" else word
        }
}
