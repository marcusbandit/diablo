package com.marcusrosado.diablo.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull

val json = Json {
    ignoreUnknownKeys = true
    coerceInputValues = true
    explicitNulls = false
    encodeDefaults = true
    isLenient = true
}

fun parseJson(text: String?): JsonElement? = if (text.isNullOrBlank()) null else runCatching { json.parseToJsonElement(text) }.getOrNull()

val JsonElement?.obj: JsonObject? get() = this as? JsonObject
val JsonElement?.list: List<JsonElement> get() = (this as? JsonArray).orEmpty()
val JsonElement?.objects: List<JsonObject> get() = list.filterIsInstance<JsonObject>()

private val JsonElement?.primitive: JsonPrimitive? get() = (this as? JsonPrimitive)?.takeIf { it !is JsonNull }

val JsonElement?.text: String? get() = primitive?.takeIf { it.isString }?.contentOrNull
val JsonElement?.number: Double? get() = primitive?.takeIf { !it.isString }?.doubleOrNull?.takeIf { it.isFinite() }
val JsonElement?.whole: Long? get() = primitive?.takeIf { !it.isString }?.let { it.longOrNull ?: it.doubleOrNull?.toLong() }
val JsonElement?.flag: Boolean? get() = primitive?.takeIf { !it.isString }?.booleanOrNull
val JsonElement?.words: String get() = primitive?.contentOrNull.orEmpty()

fun JsonObject.text(key: String): String = this[key].text.orEmpty()
fun JsonObject.number(key: String): Double? = this[key].number
fun JsonObject.whole(key: String): Long? = this[key].whole
fun JsonObject.flag(key: String): Boolean = this[key].flag == true
fun JsonObject.obj(key: String): JsonObject? = this[key].obj
fun JsonObject.objects(key: String): List<JsonObject> = this[key].objects
fun JsonObject.texts(key: String): List<String> = this[key].list.mapNotNull { it.text }

fun jsonOf(vararg pairs: Pair<String, Any?>): JsonObject = JsonObject(pairs.mapNotNull { (key, value) -> value?.let { key to jsonValue(it) } }.toMap())

fun jsonValue(value: Any?): JsonElement = when (value) {
    null -> JsonNull
    is JsonElement -> value
    is String -> JsonPrimitive(value)
    is Number -> JsonPrimitive(value)
    is Boolean -> JsonPrimitive(value)
    is Map<*, *> -> JsonObject(value.entries.associate { (k, v) -> k.toString() to jsonValue(v) })
    is Iterable<*> -> JsonArray(value.map(::jsonValue))
    else -> JsonPrimitive(value.toString())
}
