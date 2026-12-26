package com.marcusrosado.diablo.core.engine

import java.net.URI
import java.net.URLDecoder
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

data class Pairing(val host: String?, val code: String)

private val SCHEMES = setOf("diablo", "diablo-next", "diablo-native")
private val HUB = Regex("^https?://[^/\\s?#]+$", RegexOption.IGNORE_CASE)

fun pairCode(input: String): String? {
    val letters = input.uppercase().filter { it in 'A'..'Z' || it in '0'..'9' }
    return if (letters.length == 8) "${letters.take(4)}-${letters.drop(4)}" else null
}

fun hubUrl(raw: String?): String? = raw?.trim()?.trimEnd('/')?.takeIf { HUB.matches(it) && it.toHttpUrlOrNull() != null }

fun hubList(raw: List<String>): List<String> = raw.mapNotNull(::hubUrl).distinct()

fun readPairing(raw: String): Pairing? {
    val uri = runCatching { URI(raw.trim()) }.getOrNull()
    val scheme = uri?.scheme?.lowercase()
    if (uri == null || scheme == null) return pairCode(raw)?.let { Pairing(null, it) }
    val query = uri.rawQuery.orEmpty().split("&").mapNotNull { part ->
        part.split("=", limit = 2).takeIf { it.size == 2 }?.let { it[0] to URLDecoder.decode(it[1], "UTF-8") }
    }.toMap()
    val code = pairCode(query["code"].orEmpty()) ?: return null
    if (scheme in SCHEMES) {
        val named = query["host"]?.ifEmpty { null } ?: return Pairing(null, code)
        return hubUrl(named)?.let { Pairing(it, code) }
    }
    if (scheme == "http" || scheme == "https") return hubUrl("$scheme://${uri.rawAuthority}")?.let { Pairing(it, code) }
    return null
}
